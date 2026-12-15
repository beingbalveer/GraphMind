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

export interface GraphMindSettings {
  apiBaseUrl: string;
  token?: string;
  workspaceId?: string;
}

export interface ExplainSelectionInput {
  text: string;
  filePath: string;
  relativePath: string;
  startLine: number;
  endLine: number;
  languageId: string;
}

export interface NodeCreatePayload {
  role: "user";
  content: string;
  highlightedContext: string;
  metadata: {
    source: "vscode";
    filePath: string;
    relativePath: string;
    startLine: number;
    endLine: number;
    languageId: string;
  };
}

export interface NodeResponse {
  id: string;
  workspaceId: string;
  role: string;
  content: string;
  metadata?: Record<string, unknown>;
}

export interface WorkspaceSummary {
  id: string;
  name: string;
}

export interface ExplainSelectionResult {
  workspaceId: string;
  node: NodeResponse;
}

export type GraphMindClientErrorCode =
  | "INVALID_CONFIG"
  | "EMPTY_SELECTION"
  | "NO_WORKSPACE"
  | "UNAUTHORIZED"
  | "FORBIDDEN"
  | "NOT_FOUND"
  | "VALIDATION_ERROR"
  | "NETWORK_ERROR"
  | "HTTP_ERROR";

export class GraphMindClientError extends Error {
  status: number | null;
  code: GraphMindClientErrorCode;

  constructor(code: GraphMindClientErrorCode, message: string, status: number | null = null) {
    super(message);
    this.name = "GraphMindClientError";
    this.code = code;
    this.status = status;
  }
}

const defaultFetch: FetchLike = (input, init) => fetch(input, init);

export function normalizeHttpBaseUrl(input: string, label: string): string {
  const trimmed = (input ?? "").trim();
  if (!trimmed) {
    throw new GraphMindClientError("INVALID_CONFIG", `${label} is required.`);
  }
  let parsed: URL;
  try {
    parsed = new URL(trimmed);
  } catch {
    throw new GraphMindClientError("INVALID_CONFIG", `${label} must be a valid http(s) URL.`);
  }
  if (parsed.protocol !== "http:" && parsed.protocol !== "https:") {
    throw new GraphMindClientError("INVALID_CONFIG", `${label} must start with http:// or https://.`);
  }
  if (parsed.username || parsed.password || parsed.search || parsed.hash) {
    throw new GraphMindClientError(
      "INVALID_CONFIG",
      `${label} must not include credentials, a query string, or a fragment.`,
    );
  }
  return `${parsed.origin}${parsed.pathname.replace(/\/+$/, "")}`;
}

export function computeLineRange(
  start: { line: number; character: number },
  end: { line: number; character: number },
): { startLine: number; endLine: number } {
  const adjustedEndLine =
    end.character === 0 && end.line > start.line ? end.line - 1 : end.line;
  return {
    startLine: start.line + 1,
    endLine: Math.max(start.line, adjustedEndLine) + 1,
  };
}

export function buildNodePayload(input: ExplainSelectionInput): NodeCreatePayload {
  const content = (input.text ?? "").trim();
  if (!content) {
    throw new GraphMindClientError(
      "EMPTY_SELECTION",
      "Select code or text in the editor first.",
    );
  }
  if (!Number.isInteger(input.startLine) || input.startLine < 1) {
    throw new GraphMindClientError("VALIDATION_ERROR", "Start line must be 1-based.");
  }
  if (!Number.isInteger(input.endLine) || input.endLine < input.startLine) {
    throw new GraphMindClientError(
      "VALIDATION_ERROR",
      "End line must be greater than or equal to the start line.",
    );
  }
  return {
    role: "user",
    content,
    highlightedContext: content,
    metadata: {
      source: "vscode",
      filePath: input.filePath,
      relativePath: input.relativePath,
      startLine: input.startLine,
      endLine: input.endLine,
      languageId: input.languageId,
    },
  };
}

function authHeaders(token?: string): Record<string, string> {
  const headers: Record<string, string> = { Accept: "application/json" };
  if (token?.trim()) headers.Authorization = `Bearer ${token.trim()}`;
  return headers;
}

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
  return null;
}

async function requestJson<T>(
  settings: GraphMindSettings,
  path: string,
  init: { method: string; body?: unknown; headers?: Record<string, string> },
  fetchImpl: FetchLike,
): Promise<T> {
  let baseUrl: string;
  try {
    baseUrl = normalizeHttpBaseUrl(settings.apiBaseUrl, "GraphMind API base URL");
  } catch (error) {
    if (error instanceof GraphMindClientError) throw error;
    throw new GraphMindClientError("INVALID_CONFIG", "GraphMind API base URL is invalid.");
  }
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
    });
  } catch {
    throw new GraphMindClientError(
      "NETWORK_ERROR",
      "Could not reach GraphMind. Check graphmind.apiBaseUrl and your connection.",
    );
  }

  if (!response.ok) {
    const payload = await response.json().catch(() => null);
    const detail = errorDetail(payload);
    if (response.status === 401) {
      throw new GraphMindClientError(
        "UNAUTHORIZED",
        detail || "GraphMind rejected the API token. Run GraphMind: Set API Token.",
        401,
      );
    }
    if (response.status === 403) {
      throw new GraphMindClientError(
        "FORBIDDEN",
        detail || "This GraphMind account cannot write to that workspace.",
        403,
      );
    }
    if (response.status === 404) {
      throw new GraphMindClientError(
        "NOT_FOUND",
        detail || "The GraphMind resource was not found.",
        404,
      );
    }
    if (response.status === 422) {
      throw new GraphMindClientError(
        "VALIDATION_ERROR",
        detail || "GraphMind rejected the selected content.",
        422,
      );
    }
    throw new GraphMindClientError(
      "HTTP_ERROR",
      detail || response.statusText || `GraphMind request failed (${response.status}).`,
      response.status,
    );
  }
  if (response.status === 204) return null as T;
  return (await response.json()) as T;
}

export async function listWorkspaces(
  settings: GraphMindSettings,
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

export async function resolveWorkspaceId(
  settings: GraphMindSettings,
  fetchImpl: FetchLike = defaultFetch,
): Promise<string> {
  if (settings.workspaceId?.trim()) return settings.workspaceId.trim();
  const workspaces = await listWorkspaces(settings, fetchImpl);
  const first = workspaces[0];
  if (!first) {
    throw new GraphMindClientError(
      "NO_WORKSPACE",
      "No GraphMind workspace is available. Set graphmind.workspaceId or create a workspace in GraphMind.",
    );
  }
  return first.id;
}

export async function explainSelection(
  settings: GraphMindSettings,
  input: ExplainSelectionInput,
  fetchImpl: FetchLike = defaultFetch,
): Promise<ExplainSelectionResult> {
  const payload = buildNodePayload(input);
  const workspaceId = await resolveWorkspaceId(settings, fetchImpl);
  const node = await requestJson<NodeResponse>(
    settings,
    `/api/v1/workspaces/${encodeURIComponent(workspaceId)}/nodes`,
    { method: "POST", body: payload },
    fetchImpl,
  );
  if (!node || typeof node.id !== "string") {
    throw new GraphMindClientError(
      "HTTP_ERROR",
      "GraphMind returned an unexpected node response.",
    );
  }
  return { workspaceId, node };
}

export function buildWebWorkspaceUrl(webBaseUrl: string, workspaceId: string): string {
  const base = normalizeHttpBaseUrl(webBaseUrl, "GraphMind web base URL");
  return `${base}/w/${encodeURIComponent(workspaceId)}`;
}
