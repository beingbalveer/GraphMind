import type {
  DebateSession,
  DebateSessionCreateInput,
  DebateTurnInput,
} from "@graphmind/shared";
import { apiClient } from "./apiClient";

const basePath = (workspaceId: string) =>
  "/workspaces/" + encodeURIComponent(workspaceId) + "/debates";

export const listDebateSessions = (
  workspaceId: string,
  nodeId?: string,
  signal?: AbortSignal
) => {
  const query = nodeId
    ? "?nodeId=" + encodeURIComponent(nodeId)
    : "";
  return apiClient.get<DebateSession[]>(
    basePath(workspaceId) + query,
    signal ? { signal } : undefined
  );
};

export const getDebateSession = (
  workspaceId: string,
  sessionId: string,
  signal?: AbortSignal
) =>
  apiClient.get<DebateSession>(
    basePath(workspaceId) + "/" + encodeURIComponent(sessionId),
    signal ? { signal } : undefined
  );

export const startDebateSession = (
  workspaceId: string,
  input: DebateSessionCreateInput
) => apiClient.post<DebateSession>(basePath(workspaceId), input);

export const submitDebateTurn = (
  workspaceId: string,
  sessionId: string,
  input: DebateTurnInput
) =>
  apiClient.post<DebateSession>(
    basePath(workspaceId) + "/" + encodeURIComponent(sessionId) + "/turns",
    input
  );

export const summarizeDebateSession = (
  workspaceId: string,
  sessionId: string
) =>
  apiClient.post<DebateSession>(
    basePath(workspaceId) +
      "/" +
      encodeURIComponent(sessionId) +
      "/summarize",
    {}
  );

export const exitDebateSession = (workspaceId: string, sessionId: string) =>
  apiClient.post<DebateSession>(
    basePath(workspaceId) + "/" + encodeURIComponent(sessionId) + "/exit",
    {}
  );
