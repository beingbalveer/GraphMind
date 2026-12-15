import type {
  AnalogyGenerationConfig,
  AnalogySet,
  AnalogyVote,
  Comparison,
  ComparisonAttempt,
  ComparisonAttemptInput,
  ComparisonGenerateInput,
} from "@graphmind/shared";
import { apiClient } from "./apiClient";

const analogyBase = (workspaceId: string, nodeId: string) =>
  "/workspaces/" +
  encodeURIComponent(workspaceId) +
  "/nodes/" +
  encodeURIComponent(nodeId) +
  "/analogies";

const comparisonBase = (workspaceId: string) =>
  "/workspaces/" + encodeURIComponent(workspaceId) + "/comparisons";

export const getNodeAnalogies = (workspaceId: string, nodeId: string) =>
  apiClient.get<AnalogySet>(analogyBase(workspaceId, nodeId));

export const generateNodeAnalogies = (
  workspaceId: string,
  nodeId: string,
  input: AnalogyGenerationConfig = {}
) => apiClient.post<AnalogySet>(analogyBase(workspaceId, nodeId) + "/generate", input);

export const voteAnalogy = (
  workspaceId: string,
  nodeId: string,
  itemId: string,
  vote: AnalogyVote
) =>
  apiClient.put<AnalogySet>(
    analogyBase(workspaceId, nodeId) + "/" + encodeURIComponent(itemId) + "/vote",
    { vote }
  );

export const clearAnalogyVote = (
  workspaceId: string,
  nodeId: string,
  itemId: string
) =>
  apiClient.delete<void>(
    analogyBase(workspaceId, nodeId) + "/" + encodeURIComponent(itemId) + "/vote"
  );

export const listComparisons = (workspaceId: string, nodeId?: string) => {
  const query = nodeId ? "?nodeId=" + encodeURIComponent(nodeId) : "";
  return apiClient.get<Comparison[]>(comparisonBase(workspaceId) + query);
};

export const getComparison = (workspaceId: string, comparisonId: string) =>
  apiClient.get<Comparison>(
    comparisonBase(workspaceId) + "/" + encodeURIComponent(comparisonId)
  );

export const generateComparison = (
  workspaceId: string,
  input: ComparisonGenerateInput
) => apiClient.post<Comparison>(comparisonBase(workspaceId), input);

export const submitComparisonAttempt = (
  workspaceId: string,
  comparisonId: string,
  input: ComparisonAttemptInput
) =>
  apiClient.post<ComparisonAttempt>(
    comparisonBase(workspaceId) + "/" + encodeURIComponent(comparisonId) + "/attempts",
    input
  );
