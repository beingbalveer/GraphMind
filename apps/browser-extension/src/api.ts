import {
  buildCapturePayload,
  buildRoadmapPrompt,
  buildRoadmapTitle,
  CaptureValidationError,
  isPublicReferenceUrl,
  normalizePageUrl,
  type PageCapture,
} from "./capture";
import { normalizeBaseUrl, SettingsValidationError } from "./settings";

export interface ApiResponseLike {
  ok: boolean;
  status: number;
  statusText?: string;
  json(): Promise<unknown>;
}

export type FetchLike = (
  input: string,
  init?: RequestInit,
) => Promise<ApiResponseLike>;

export interface WorkspaceSummary {
  id: string;
  name: string;
}

export interface NodeResponse {
  id: string;
  workspaceId: string;
  role: string;
  content: string;
  metadata?: Record<string, unknown>;
}

export interface RoadmapJobResponse {
  id: string;
  status?: string;
  title?: string;
}

export interface ExtensionRequestSettings {
  apiBaseUrl: string;
  workspaceId?: string;
  token?: string;
}

export type GraphMindErrorCode =
  | "INVALID_CONFIG"
  | "INVALID_CAPTURE"
  | "NO_WORKSPACE"
  | "UNAUTHORIZED"
  | "FORBIDDEN"
  | "NOT_FOUND"
  | "VALIDATION_ERROR"
  | "NETWORK_ERROR"
  | "HTTP_ERROR";

export class GraphMindApiError extends Error {
  status: number | null;
  code: GraphMindErrorCode;

  constructor(code: GraphMindErrorCode, message: string, status: number | null = null) {
    super(message);
    this.name = "GraphMindApiError";
    this.code = code;
    this.status = status;
  }
}

const defaultFetch: FetchLike = (input, init) => fetch(input, init);

function errorDetail(body: unknown): string | null {
  if (!body || typeof body !== "object") return null;
  const data = body as Record<string, unknown>;
  const error = data.error;
  if (error && typeof error === "object") {
    const message = (error as Record<string, unknown>).message;
    if (typeof message === "string" && message.trim()) return message.trim();
  }
  if (typeof data.detail === "string" && data.detail.trim()) return data.detail.trim();
  if (Array.isArray(data.detail)) {
    const first = data.detail[0] as Record<string, unknown> | undefined;
    if (first && typeof first.msg === "string") return first.msg;
  }
  if (typeof data.message === "string" && data.message.trim()) return data.message.trim();
  return null;
}

function authHeaders(token?: string): Record<string, string> {
  const headers: Record<string, string> = { Accept: "application/json" };
  if (token?.trim()) headers.Authorization = `Bearer ${token.trim()}`;
  return headers;
}

function baseUrlOf(settings: ExtensionRequestSettings): string {
  try {
    return normalizeBaseUrl(settings.apiBaseUrl);
  } catch (error) {
    throw new GraphMindApiError(
      "INVALID_CONFIG",
      error instanceof SettingsValidationError
        ? error.message
        : "GraphMind base URL is not configured.",
    );
  }
}

async function requestJson<T>(
  settings: ExtensionRequestSettings,
  path: string,
  init: { method: string; body?: unknown; headers?: Record<string, string> },
  fetchImpl: FetchLike,
): Promise<T> {
  const baseUrl = baseUrlOf(settings);
  const headers: Record<string, string> = {
    ...authHeaders(settings.token),
    ...(init.headers ?? {}),
  };
  let body: string | undefined;
  if (init.body !== undefined) {
    headers["Content-Type"] = "application/json";
    body = JSON.stringify(init.body);
  }

  let response: ApiResponseLike;
  try {
    response = await fetchImpl(`${baseUrl}${path}`, {
      method: init.method,
      headers,
      body,
      credentials: "include",
    });
  } catch {
    throw new GraphMindApiError(
      "NETWORK_ERROR",
      "Could not reach GraphMind. Check the base URL and your connection.",
    );
  }

  if (!response.ok) {
    const payload = await response.json().catch(() => null);
    const detail = errorDetail(payload);
    const fallback = response.statusText || `Request failed with status ${response.status}`;
    if (response.status === 401) {
      throw new GraphMindApiError(
        "UNAUTHORIZED",
        detail || "Sign in to GraphMind or configure an API token in extension settings.",
        401,
      );
    }
    if (response.status === 403) {
      throw new GraphMindApiError(
        "FORBIDDEN",
        detail || "Your account cannot write to this GraphMind workspace.",
        403,
      );
    }
    if (response.status === 404) {
      throw new GraphMindApiError(
        "NOT_FOUND",
        detail || "The requested GraphMind resource was not found.",
        404,
      );
    }
    if (response.status === 422) {
      throw new GraphMindApiError(
        "VALIDATION_ERROR",
        detail || "GraphMind rejected the request payload.",
        422,
      );
    }
    throw new GraphMindApiError("HTTP_ERROR", detail || fallback, response.status);
  }

  if (response.status === 204) return null as T;
  return (await response.json()) as T;
}

export async function listWorkspaces(
  settings: ExtensionRequestSettings,
  fetchImpl: FetchLike = defaultFetch,
): Promise<WorkspaceSummary[]> {
  const response = await requestJson<{
    workspaces?: Array<{ id?: unknown; name?: unknown }>;
  }>(
    settings,
    "/api/v1/workspaces?limit=100&offset=0",
    { method: "GET" },
    fetchImpl,
  );
  const rows = Array.isArray(response?.workspaces) ? response.workspaces : [];
  return rows
    .filter((row) => typeof row?.id === "string" && row.id)
    .map((row) => ({
      id: String(row.id),
      name: typeof row.name === "string" && row.name.trim() ? row.name : "Untitled workspace",
    }));
}

export async function resolveActiveWorkspace(
  settings: ExtensionRequestSettings,
  fetchImpl: FetchLike = defaultFetch,
): Promise<string> {
  if (settings.workspaceId?.trim()) return settings.workspaceId.trim();
  const workspaces = await listWorkspaces(settings, fetchImpl);
  const first = workspaces[0];
  if (!first) {
    throw new GraphMindApiError(
      "NO_WORKSPACE",
      "No GraphMind workspace is available. Create one in GraphMind or choose one in extension settings.",
    );
  }
  return first.id;
}

export interface CreateNodeOptions {
  workspaceId?: string;
  role?: "user" | "system";
}

export async function createNode(
  settings: ExtensionRequestSettings,
  rawCapture: Partial<PageCapture> & { url: string },
  fetchImpl: FetchLike = defaultFetch,
  options: CreateNodeOptions = {},
): Promise<NodeResponse> {
  let capture: PageCapture;
  try {
    capture = buildCapturePayload(rawCapture);
  } catch (error) {
    throw new GraphMindApiError(
      "INVALID_CAPTURE",
      error instanceof CaptureValidationError
        ? error.message
        : "Capture payload is invalid.",
    );
  }
  const workspaceId =
    options.workspaceId?.trim() ||
    settings.workspaceId?.trim() ||
    (await resolveActiveWorkspace(settings, fetchImpl));

  const response = await requestJson<NodeResponse>(
    settings,
    `/api/v1/workspaces/${encodeURIComponent(workspaceId)}/nodes`,
    {
      method: "POST",
      body: {
        role: options.role ?? "user",
        content: capture.selection,
        highlightedContext: capture.selection,
        metadata: {
          source: "browser-extension",
          sourceUrl: capture.url,
          pageTitle: capture.title,
          capturedAt: capture.capturedAt,
        },
      },
    },
    fetchImpl,
  );
  if (!response || typeof response.id !== "string") {
    throw new GraphMindApiError(
      "HTTP_ERROR",
      "GraphMind returned an unexpected node response.",
    );
  }
  return response;
}

export interface RoadmapFromPageOptions {
  fetchImpl?: FetchLike;
  idempotencyKey?: string;
}

export function generateIdempotencyKey(): string {
  const cryptoApi = globalThis.crypto;
  if (cryptoApi && typeof cryptoApi.randomUUID === "function") {
    return cryptoApi.randomUUID();
  }
  return "xxxxxxxx-xxxx-4xxx-yxxx-xxxxxxxxxxxx".replace(/[xy]/g, (char) => {
    const random = Math.floor(Math.random() * 16);
    const value = char === "x" ? random : (random & 0x3) | 0x8;
    return value.toString(16);
  });
}

export async function generateRoadmapFromPage(
  settings: ExtensionRequestSettings,
  rawCapture: Partial<PageCapture> & { url: string },
  options: RoadmapFromPageOptions = {},
): Promise<RoadmapJobResponse> {
  let capture: PageCapture;
  try {
    const url = normalizePageUrl(rawCapture.url);
    const title = (rawCapture.title ?? "").replace(/\s+/g, " ").trim() || new URL(url).hostname;
    capture = {
      selection: (rawCapture.selection ?? "").replace(/\s+/g, " ").trim(),
      url,
      title,
      capturedAt: rawCapture.capturedAt ?? new Date().toISOString(),
    };
  } catch (error) {
    throw new GraphMindApiError(
      "INVALID_CAPTURE",
      error instanceof CaptureValidationError
        ? error.message
        : "Page capture is invalid.",
    );
  }
  const key = options.idempotencyKey?.trim() || generateIdempotencyKey();
  const body: Record<string, unknown> = {
    title: buildRoadmapTitle(capture),
    prompt: buildRoadmapPrompt(capture),
  };
  if (isPublicReferenceUrl(capture.url)) {
    body.referenceUrl = capture.url;
  }
  const response = await requestJson<RoadmapJobResponse>(
    settings,
    "/api/v1/roadmap/jobs",
    {
      method: "POST",
      headers: { "Idempotency-Key": key },
      body,
    },
    options.fetchImpl ?? defaultFetch,
  );
  if (!response || typeof response.id !== "string") {
    throw new GraphMindApiError(
      "HTTP_ERROR",
      "GraphMind returned an unexpected roadmap job response.",
    );
  }
  return response;
}

export function workspaceWebUrl(settings: ExtensionRequestSettings, workspaceId: string): string {
  const base = baseUrlOf(settings);
  return `${base}/w/${encodeURIComponent(workspaceId)}`;
}
