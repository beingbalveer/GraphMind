import { apiClient } from "./apiClient";
import type { GraphSnapshotNode } from "./workspaceApi";

export type AnnotationType = "note" | "insight" | "confusion" | "mastery";

export type ReexplainAngle =
  | "simpler"
  | "technical"
  | "code_examples"
  | "visual"
  | "tutorial";

export interface NodeAnnotation {
  id: string;
  workspaceId: string;
  nodeId: string;
  userId: string;
  type: AnnotationType;
  content: string;
  createdAt: string;
  updatedAt: string;
}

export interface CreateAnnotationInput {
  type: AnnotationType;
  content: string;
}

export interface UpdateAnnotationInput {
  type?: AnnotationType;
  content?: string;
}

export interface ReexplainInput {
  angle: ReexplainAngle;
  provider?: string;
  model?: string;
  apiKey?: string;
  baseUrl?: string;
}

export interface ReexplainResponse {
  node: GraphSnapshotNode;
  angle: ReexplainAngle;
  sourceNodeId: string;
  edgeId: string;
}

export const ANNOTATION_TYPE_OPTIONS: Array<{
  id: AnnotationType;
  label: string;
}> = [
  { id: "note", label: "Note" },
  { id: "insight", label: "Insight" },
  { id: "confusion", label: "Confusion" },
  { id: "mastery", label: "Mastery" },
];

export const REEXPLAIN_ANGLE_OPTIONS: Array<{
  id: ReexplainAngle;
  label: string;
}> = [
  { id: "simpler", label: "Simpler language" },
  { id: "technical", label: "More technical depth" },
  { id: "code_examples", label: "With code examples" },
  { id: "visual", label: "With a visual/diagram description" },
  { id: "tutorial", label: "As a step-by-step tutorial" },
];

const workspaceBase = (workspaceId: string) =>
  "/workspaces/" + encodeURIComponent(workspaceId);

const nodeBase = (workspaceId: string, nodeId: string) =>
  workspaceBase(workspaceId) + "/nodes/" + encodeURIComponent(nodeId);

export const listWorkspaceAnnotations = (workspaceId: string) =>
  apiClient.get<NodeAnnotation[]>(workspaceBase(workspaceId) + "/annotations");

export const listNodeAnnotations = (workspaceId: string, nodeId: string) =>
  apiClient.get<NodeAnnotation[]>(nodeBase(workspaceId, nodeId) + "/annotations");

export const createNodeAnnotation = (
  workspaceId: string,
  nodeId: string,
  input: CreateAnnotationInput
) =>
  apiClient.post<NodeAnnotation>(
    nodeBase(workspaceId, nodeId) + "/annotations",
    input
  );

export const updateNodeAnnotation = (
  workspaceId: string,
  nodeId: string,
  annotationId: string,
  input: UpdateAnnotationInput
) =>
  apiClient.patch<NodeAnnotation>(
    nodeBase(workspaceId, nodeId) +
      "/annotations/" +
      encodeURIComponent(annotationId),
    input
  );

export const deleteNodeAnnotation = (
  workspaceId: string,
  nodeId: string,
  annotationId: string
) =>
  apiClient.delete<void>(
    nodeBase(workspaceId, nodeId) +
      "/annotations/" +
      encodeURIComponent(annotationId)
  );

export const reexplainNode = (
  workspaceId: string,
  nodeId: string,
  input: ReexplainInput
) =>
  apiClient.post<ReexplainResponse>(
    nodeBase(workspaceId, nodeId) + "/reexplain",
    input
  );
