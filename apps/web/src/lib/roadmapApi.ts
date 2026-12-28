import { apiFetch } from "./apiClient";

export interface RoadmapGenerateRequest {
  goal: string;
  level?: "beginner" | "intermediate" | "advanced";
  focus?: "concepts" | "projects" | "interview";
  provider?: string;
  model?: string;
}

export interface RoadmapGenerateResponse {
  workspaceId: string;
  rootNodeId: string;
  topicCount: number;
  title: string;
  description?: string;
}

export async function generateRoadmap(
  request: RoadmapGenerateRequest,
): Promise<RoadmapGenerateResponse> {
  return apiFetch<RoadmapGenerateResponse>("/roadmap/generate", {
    method: "POST",
    body: JSON.stringify(request),
  });
}

import type {
  RoadmapRequest,
  JobSnapshot,
  JobReferenceData,
  CurriculumView,
  DailyPlanData,
  TopicBrief,
  TopicSessionSummary,
} from "./roadmapTypes";
const jobPath = (id: string) => `/roadmap/jobs/${encodeURIComponent(id)}`;
const curriculumPath = (id: string) =>
  `/workspaces/${encodeURIComponent(id)}/roadmap`;

export const createRoadmapJob = (request: RoadmapRequest, key: string) =>
  apiFetch<JobSnapshot>("/roadmap/jobs", {
    method: "POST",
    headers: { "Idempotency-Key": key },
    body: JSON.stringify(request),
  });
export function attachRoadmapFile(jobId: string, file: File) {
  const body = new FormData();
  body.append("file", file);
  return apiFetch<JobReferenceData>(`${jobPath(jobId)}/references`, {
    method: "POST",
    body,
  });
}
export const attachRoadmapLink = (jobId: string, url: string) =>
  apiFetch<JobReferenceData>(`${jobPath(jobId)}/references`, {
    method: "POST",
    body: JSON.stringify({ url }),
  });
export const startRoadmapJob = (jobId: string) =>
  apiFetch<JobSnapshot>(`${jobPath(jobId)}/start`, { method: "POST" });
export const listRoadmapJobs = (signal?: AbortSignal) =>
  apiFetch<JobSnapshot[]>("/roadmap/jobs", { signal });
export const readRoadmapJob = (jobId: string, signal?: AbortSignal) =>
  apiFetch<JobSnapshot>(jobPath(jobId), { signal });
export const answerRoadmapQuestion = (
  jobId: string,
  questionId: string,
  answer: string,
) =>
  apiFetch<JobSnapshot>(`${jobPath(jobId)}/answers`, {
    method: "POST",
    body: JSON.stringify({ questionId, answer }),
  });
export const cancelRoadmapJob = (jobId: string) =>
  apiFetch<JobSnapshot>(`${jobPath(jobId)}/cancel`, { method: "POST" });
export const retryRoadmapJob = (jobId: string) =>
  apiFetch<JobSnapshot>(`${jobPath(jobId)}/retry`, { method: "POST" });
export const removeRoadmapJob = (jobId: string) =>
  apiFetch<JobSnapshot>(`${jobPath(jobId)}`, { method: "DELETE" });
export const readRoadmap = (workspaceId: string, signal?: AbortSignal) =>
  apiFetch<CurriculumView>(curriculumPath(workspaceId), { signal });
export const readDailyPlan = (workspaceId: string, signal?: AbortSignal) =>
  apiFetch<DailyPlanData>(`${curriculumPath(workspaceId)}/daily-plan`, { signal });
export const catchUpDailyPlan = (workspaceId: string) =>
  apiFetch<DailyPlanData>(`${curriculumPath(workspaceId)}/daily-plan/catch-up`, {
    method: "POST",
  });
export const readTopicBrief = (
  workspaceId: string,
  topicId: string,
  signal?: AbortSignal,
) =>
  apiFetch<TopicBrief>(
    `${curriculumPath(workspaceId)}/topics/${encodeURIComponent(topicId)}`,
    { signal },
  );

import type {
  TopicSessionData,
  TopicProgressData,
  KnowledgeCheckData,
  PracticeStateData,
  PracticeDraftRequest,
  PracticeDraftData,
  CheckRequest,
} from "./roadmapTypes";
export const openTopicSession = (
  workspaceId: string,
  topicId: string,
  key: string,
  fresh = false,
) =>
  apiFetch<TopicSessionData>(
    `${curriculumPath(workspaceId)}/topics/${encodeURIComponent(topicId)}/sessions`,
    {
      method: "POST",
      headers: { "Idempotency-Key": key },
      body: JSON.stringify({ fresh }),
    },
  );
export const readTopicSession = (
  workspaceId: string,
  sessionId: string,
  signal?: AbortSignal,
) =>
  apiFetch<TopicSessionData>(
    `${curriculumPath(workspaceId)}/sessions/${encodeURIComponent(sessionId)}`,
    { signal },
  );
export const listTopicSessions = (
  workspaceId: string,
  topicId: string,
  limit = 20,
  signal?: AbortSignal,
) =>
  apiFetch<{ sessions: TopicSessionSummary[] }>(
    `${curriculumPath(workspaceId)}/topics/${encodeURIComponent(topicId)}/sessions?limit=${Math.min(50, Math.max(1, limit))}`,
    { signal },
  );
export const setTopicProgress = (
  workspaceId: string,
  topicId: string,
  status: TopicProgressData["status"],
) =>
  apiFetch<TopicProgressData>(
    `${curriculumPath(workspaceId)}/topics/${encodeURIComponent(topicId)}/progress`,
    { method: "PATCH", body: JSON.stringify({ status }) },
  );
export const recordTopicCheck = (
  workspaceId: string,
  topicId: string,
  sessionId: string,
) =>
  apiFetch<KnowledgeCheckData>(
    `${curriculumPath(workspaceId)}/topics/${encodeURIComponent(topicId)}/checks`,
    { method: "POST", body: JSON.stringify({ sessionId }) },
  );
export const readTopicPracticeState = (
  workspaceId: string,
  topicId: string,
  signal?: AbortSignal,
) =>
  apiFetch<PracticeStateData>(
    `${curriculumPath(workspaceId)}/topics/${encodeURIComponent(topicId)}/checks`,
    { signal },
  );
export const savePracticeDraft = (
  workspaceId: string,
  topicId: string,
  request: PracticeDraftRequest,
) =>
  apiFetch<PracticeDraftData>(
    `${curriculumPath(workspaceId)}/topics/${encodeURIComponent(topicId)}/checks/draft`,
    {
      method: "PUT",
      body: JSON.stringify(request),
    },
  );
export const deletePracticeDraft = (
  workspaceId: string,
  topicId: string,
) =>
  apiFetch<void>(
    `${curriculumPath(workspaceId)}/topics/${encodeURIComponent(topicId)}/checks/draft`,
    { method: "DELETE" },
  );
export const submitPracticeAttempt = (
  workspaceId: string,
  topicId: string,
  request: CheckRequest,
) =>
  apiFetch<KnowledgeCheckData>(
    `${curriculumPath(workspaceId)}/topics/${encodeURIComponent(topicId)}/checks`,
    {
      method: "POST",
      body: JSON.stringify(request),
    },
  );

import type {
  PrerequisiteValidationRequest,
  PrerequisiteValidationResult,
  SelfAssessmentStatus,
  TopicSelfAssessmentData,
} from "./roadmapTypes";
export const validatePrerequisites = (
  workspaceId: string,
  request: PrerequisiteValidationRequest,
  signal?: AbortSignal,
) =>
  apiFetch<PrerequisiteValidationResult>(
    `${curriculumPath(workspaceId)}/prerequisites/validate`,
    { method: "POST", body: JSON.stringify(request), signal },
  );
export const setTopicSelfAssessment = (
  workspaceId: string,
  topicId: string,
  status: SelfAssessmentStatus,
) =>
  apiFetch<TopicSelfAssessmentData>(
    `${curriculumPath(workspaceId)}/topics/${encodeURIComponent(topicId)}/self-assessment`,
    { method: "POST", body: JSON.stringify({ status }) },
  );

import type {
  EditRequest,
  RevisionSummary,
  ArchivedTopic,
  SourceData,
} from "./roadmapTypes";
export const saveRoadmapEdits = (workspaceId: string, request: EditRequest) =>
  apiFetch<CurriculumView>(curriculumPath(workspaceId), {
    method: "PATCH",
    body: JSON.stringify(request),
  });
export const listRoadmapRevisions = (
  workspaceId: string,
  signal?: AbortSignal,
) =>
  apiFetch<RevisionSummary[]>(`${curriculumPath(workspaceId)}/revisions`, {
    signal,
  });
export const readArchivedTopics = (workspaceId: string, signal?: AbortSignal) =>
  apiFetch<ArchivedTopic[]>(`${curriculumPath(workspaceId)}/archived-topics`, {
    signal,
  });
export const restoreRoadmapRevision = (
  workspaceId: string,
  revisionId: string,
  baseRevisionId: string,
  historyRemovalAck = false,
) =>
  apiFetch<CurriculumView>(
    `${curriculumPath(workspaceId)}/revisions/${encodeURIComponent(revisionId)}/restore`,
    {
      method: "POST",
      body: JSON.stringify({ baseRevisionId, historyRemovalAck }),
    },
  );
export const inspectRoadmapSource = (workspaceId: string, url: string) =>
  apiFetch<SourceData>(`${curriculumPath(workspaceId)}/sources/inspect`, {
    method: "POST",
    body: JSON.stringify({ url }),
  });

import type { RefinementRequest, RevisionProposalData } from "./roadmapTypes";
export const requestRoadmapRefinement = (
  workspaceId: string,
  request: RefinementRequest,
  key: string,
) =>
  apiFetch<JobSnapshot>(`${curriculumPath(workspaceId)}/refinements`, {
    method: "POST",
    headers: { "Idempotency-Key": key },
    body: JSON.stringify(request),
  });
export interface RoadmapPromotionRequest {
  sourceChatId: string;
  sourceNodeId: string;
  targetContainerId: string;
  baseRevisionId: string;
  instruction?: string;
}
export const requestRoadmapPromotion = (
  workspaceId: string,
  request: RoadmapPromotionRequest,
  key: string,
) =>
  apiFetch<JobSnapshot>(`${curriculumPath(workspaceId)}/promotions`, {
    method: "POST",
    headers: { "Idempotency-Key": key },
    body: JSON.stringify(request),
  });
export const readRoadmapProposal = (
  workspaceId: string,
  revisionId: string,
  signal?: AbortSignal,
) =>
  apiFetch<RevisionProposalData>(
    `${curriculumPath(workspaceId)}/revisions/${encodeURIComponent(revisionId)}/proposal`,
    { signal },
  );
export const applyRoadmapRevision = (
  workspaceId: string,
  revisionId: string,
  baseRevisionId: string,
  historyRemovalAck = false,
) =>
  apiFetch<CurriculumView>(
    `${curriculumPath(workspaceId)}/revisions/${encodeURIComponent(revisionId)}/apply`,
    {
      method: "POST",
      body: JSON.stringify({ baseRevisionId, historyRemovalAck }),
    },
  );
export const rejectRoadmapProposal = (
  workspaceId: string,
  revisionId: string,
) =>
  apiFetch<void>(
    `${curriculumPath(workspaceId)}/revisions/${encodeURIComponent(revisionId)}/reject`,
    { method: "POST" },
  );
