import { apiClient } from "./apiClient";

export interface ChallengeReview {
  summary: string;
  whatIsRight: string[];
  whatIsWrong: string[];
  nextSteps: string[];
}

export interface ChallengeSubmission {
  id: string;
  challengeId: string;
  code: string;
  reviewStatus: "completed" | "unavailable";
  review: ChallengeReview | null;
  reviewError: string | null;
  createdAt: string;
}

export interface CodeChallenge {
  id: string;
  workspaceId: string;
  nodeId: string;
  sourceNodeId: string;
  problemStatement: string;
  starterCode: string;
  language: string;
  createdAt: string;
  updatedAt: string;
  latestSubmission: ChallengeSubmission | null;
}

export interface ChallengeGenerationConfig {
  provider?: string;
  model?: string;
  apiKey?: string;
  baseUrl?: string;
}

export interface ChallengeGenerateInput extends ChallengeGenerationConfig {
  language?: string;
}

export interface ChallengeSubmitInput extends ChallengeGenerationConfig {
  code: string;
}

const workspaceBase = (workspaceId: string) =>
  "/workspaces/" + encodeURIComponent(workspaceId);

export const generateCodeChallenge = (
  workspaceId: string,
  nodeId: string,
  input: ChallengeGenerateInput = {},
) =>
  apiClient.post<CodeChallenge>(
    workspaceBase(workspaceId) +
      "/nodes/" +
      encodeURIComponent(nodeId) +
      "/challenges/generate",
    input,
  );

export const getCodeChallenge = (workspaceId: string, challengeId: string) =>
  apiClient.get<CodeChallenge>(
    workspaceBase(workspaceId) +
      "/challenges/" +
      encodeURIComponent(challengeId),
  );

export const submitChallengeCode = (
  workspaceId: string,
  challengeId: string,
  input: ChallengeSubmitInput,
) =>
  apiClient.post<ChallengeSubmission>(
    workspaceBase(workspaceId) +
      "/challenges/" +
      encodeURIComponent(challengeId) +
      "/submissions",
    input,
  );
