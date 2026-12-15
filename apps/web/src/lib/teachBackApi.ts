import type {
  TeachBackEvaluation,
  TeachBackEvaluationInput,
  TeachBackSession,
} from "@graphmind/shared";
import { apiClient } from "./apiClient";

export type TeachBackGenerationConfig = Pick<
  TeachBackEvaluationInput,
  "provider" | "model" | "apiKey" | "baseUrl"
>;

const basePath = (workspaceId: string, nodeId: string) =>
  "/workspaces/" +
  encodeURIComponent(workspaceId) +
  "/nodes/" +
  encodeURIComponent(nodeId) +
  "/teach-back";

export const listTeachBackSessions = (
  workspaceId: string,
  nodeId: string,
  signal?: AbortSignal
) =>
  apiClient.get<TeachBackSession[]>(
    basePath(workspaceId, nodeId) + "/sessions",
    signal ? { signal } : undefined
  );

export const getTeachBackSession = (
  workspaceId: string,
  nodeId: string,
  sessionId: string,
  signal?: AbortSignal
) =>
  apiClient.get<TeachBackSession>(
    basePath(workspaceId, nodeId) +
      "/sessions/" +
      encodeURIComponent(sessionId),
    signal ? { signal } : undefined
  );

export const startTeachBackSession = (workspaceId: string, nodeId: string) =>
  apiClient.post<TeachBackSession>(
    basePath(workspaceId, nodeId) + "/sessions",
    {}
  );

export const evaluateTeachBackSession = (
  workspaceId: string,
  nodeId: string,
  sessionId: string,
  input: TeachBackEvaluationInput
) =>
  apiClient.post<TeachBackEvaluation>(
    basePath(workspaceId, nodeId) +
      "/sessions/" +
      encodeURIComponent(sessionId) +
      "/evaluations",
    input
  );

export const completeTeachBackSession = (
  workspaceId: string,
  nodeId: string,
  sessionId: string
) =>
  apiClient.post<TeachBackSession>(
    basePath(workspaceId, nodeId) +
      "/sessions/" +
      encodeURIComponent(sessionId) +
      "/complete",
    {}
  );
