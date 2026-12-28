/**
 * Unified, Typed API Client for GraphMind Frontend.
 *
 * Enforces same-origin routing via Next.js rewrites (/api/v1/...),
 * automatically attaches credentials: "include" for HttpOnly cookies,
 * and intercepts 401 Unauthorized responses with silent token refresh and request replay.
 */

export class ApiError extends Error {
  status: number;
  detail: string;
  code?: string;
  recoverable?: boolean;
  nextAction?: string;

  constructor(status: number, detail: string, guidance?: { code?: string; recoverable?: boolean; nextAction?: string }) {
    super(detail || `API Request Failed with status ${status}`);
    this.name = "ApiError";
    this.status = status;
    this.detail = detail;
    this.code = guidance?.code;
    this.recoverable = guidance?.recoverable;
    this.nextAction = guidance?.nextAction;
  }
}

let isRefreshing = false;
let refreshSubscribers: Array<(ok: boolean) => void> = [];

function onRefreshed(ok: boolean) {
  refreshSubscribers.forEach((callback) => callback(ok));
  refreshSubscribers = [];
}

function addRefreshSubscriber(callback: (ok: boolean) => void) {
  refreshSubscribers.push(callback);
}

function resolveApiUrl(endpoint: string): string {
  const normalized = endpoint.startsWith("/") ? endpoint : `/${endpoint}`;
  return normalized.startsWith("/api/v1") ? normalized : `/api/v1${normalized}`;
}

function shouldAttemptRefresh(url: string): boolean {
  return (
    !url.includes("/api/v1/auth/login") &&
    !url.includes("/api/v1/auth/register") &&
    !url.includes("/api/v1/auth/refresh") &&
    !url.includes("/api/v1/auth/google")
  );
}

async function refreshAccessToken(): Promise<void> {
  if (!isRefreshing) {
    isRefreshing = true;
    try {
      const refreshResponse = await fetch("/api/v1/auth/refresh", {
        method: "POST",
        credentials: "include",
      });

      if (refreshResponse.ok) {
        isRefreshing = false;
        onRefreshed(true);
      } else {
        isRefreshing = false;
        onRefreshed(false);
        if (typeof window !== "undefined") {
          const currentPath = window.location.pathname;
          if (!currentPath.startsWith("/login")) {
            window.location.href = `/login?next=${encodeURIComponent(currentPath)}`;
          }
        }
        throw new ApiError(401, "Session expired. Please sign in again.");
      }
    } catch (err) {
      isRefreshing = false;
      onRefreshed(false);
      throw err;
    }
  } else {
    // Wait for the active refresh request to resolve
    const refreshOk = await new Promise<boolean>((resolve) => {
      addRefreshSubscriber(resolve);
    });

    if (!refreshOk) {
      throw new ApiError(401, "Session expired. Please sign in again.");
    }
  }
}

/**
 * Perform a request with the shared 401 silent-refresh-and-replay flow. Both JSON
 * and blob callers rely on this so expired access tokens are transparently
 * refreshed and replayed once.
 */
async function fetchWithAuthReplay(url: string, fetchConfig: RequestInit): Promise<Response> {
  const response = await fetch(url, fetchConfig);
  if (response.status !== 401 || !shouldAttemptRefresh(url)) {
    return response;
  }
  await refreshAccessToken();
  // Replay the original request once
  return fetch(url, fetchConfig);
}

interface ApiErrorPayload {
  detail?: string | Array<{ msg?: string }>;
  error?: {
    code?: string;
    message?: string;
    recoverable?: boolean;
    nextAction?: string;
    details?: Array<{ msg?: string }>;
  };
}

function apiErrorFromPayload(
  status: number,
  errorData: ApiErrorPayload,
  statusText: string
): ApiError {
  const validationMsg =
    errorData.error?.details?.[0]?.msg ||
    (Array.isArray(errorData.detail) ? errorData.detail[0]?.msg : null);
  const detail =
    validationMsg ||
    (typeof errorData.detail === "string" ? errorData.detail : null) ||
    errorData.error?.message ||
    statusText;
  return new ApiError(status, detail, errorData.error);
}

export async function apiFetch<T = unknown>(
  endpoint: string,
  options: RequestInit = {}
): Promise<T> {
  const url = resolveApiUrl(endpoint);

  const isFormData = typeof FormData !== "undefined" && options.body instanceof FormData;

  const headers: Record<string, string> = {
    ...(isFormData ? {} : { "Content-Type": "application/json" }),
    ...((options.headers as Record<string, string>) || {}),
  };

  const fetchConfig: RequestInit = {
    ...options,
    credentials: "include",
    headers,
  };

  const response = await fetchWithAuthReplay(url, fetchConfig);

  if (!response.ok) {
    const errorData = await response.json().catch(() => ({}));
    throw apiErrorFromPayload(response.status, errorData, response.statusText);
  }

  if (response.status === 204) {
    return null as T;
  }

  return response.json();
}

/**
 * Auth-aware GET for binary/streamed responses (e.g. workspace exports). Applies
 * the same 401 silent refresh/replay as apiFetch and throws ApiError envelopes.
 */
export async function apiFetchBlob(
  endpoint: string,
  options: RequestInit = {}
): Promise<Response> {
  const url = resolveApiUrl(endpoint);
  const fetchConfig: RequestInit = {
    ...options,
    credentials: "include",
  };
  const response = await fetchWithAuthReplay(url, fetchConfig);
  if (!response.ok) {
    const errorData = await response.json().catch(() => ({}));
    const detail =
      errorData.error?.message ||
      (typeof errorData.detail === "string" ? errorData.detail : null) ||
      response.statusText ||
      "Request failed";
    throw new ApiError(response.status, detail, errorData.error);
  }
  return response;
}

export const apiClient = {
  get: <T = unknown>(endpoint: string, options?: RequestInit) =>
    apiFetch<T>(endpoint, { ...options, method: "GET" }),

  post: <T = unknown>(endpoint: string, body?: unknown, options?: RequestInit) =>
    apiFetch<T>(endpoint, {
      ...options,
      method: "POST",
      body: body instanceof FormData ? body : body ? JSON.stringify(body) : undefined,
    }),

  patch: <T = unknown>(endpoint: string, body?: unknown, options?: RequestInit) =>
    apiFetch<T>(endpoint, {
      ...options,
      method: "PATCH",
      body: body instanceof FormData ? body : body ? JSON.stringify(body) : undefined,
    }),

  put: <T = unknown>(endpoint: string, body?: unknown, options?: RequestInit) =>
    apiFetch<T>(endpoint, {
      ...options,
      method: "PUT",
      body: body instanceof FormData ? body : body ? JSON.stringify(body) : undefined,
    }),

  delete: <T = unknown>(endpoint: string, options?: RequestInit) =>
    apiFetch<T>(endpoint, { ...options, method: "DELETE" }),
};
