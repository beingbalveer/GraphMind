/**
 * Typed client for the study session planner and daily revision digest.
 */

import { apiFetch } from "./apiClient";

export type StudyPlanItemKind = "review" | "lesson" | "quiz" | "concept";
export type StudyPlanTargetKind = "flashcard" | "concept" | "node" | "topic";

export interface PlannerTargetRef {
  workspaceId?: string;
  flashcardId?: string;
  sourceNodeId?: string;
  conceptId?: string;
  nodeId?: string;
  chatId?: string;
  roadmapId?: string;
  topicId?: string;
}

export interface StudyPlanItem {
  id: string;
  planId: string;
  position: number;
  kind: StudyPlanItemKind;
  title: string;
  reason: string;
  minutes: number;
  targetKind: StudyPlanTargetKind;
  targetRef: PlannerTargetRef;
  completed: boolean;
  completedAt: string | null;
}

export interface StudyPlan {
  id: string;
  workspaceId: string;
  availableMinutes: number;
  totalMinutes: number;
  completed: boolean;
  completedAt: string | null;
  createdAt: string;
  updatedAt: string;
  items: StudyPlanItem[];
}

export interface DigestConceptReview {
  conceptId: string;
  name: string;
  description: string | null;
  masteryLevel: string;
  reason: string;
  targetRef: PlannerTargetRef;
}

export interface DigestQuizOption {
  id: string;
  text: string;
  isCorrect: boolean;
}

export interface DigestQuiz {
  sourceKind: "flashcard" | "concept";
  question: string;
  answer: string;
  mode: "choices" | "reveal";
  options: DigestQuizOption[];
  targetRef: PlannerTargetRef;
}

export interface DigestInsight {
  title: string;
  body: string;
  conceptIds: string[];
  targetRef: PlannerTargetRef;
}

export interface DigestPayload {
  concepts: DigestConceptReview[];
  quiz: DigestQuiz | null;
  insight: DigestInsight | null;
}

export interface DailyDigest {
  id: string;
  workspaceId: string;
  digestDate: string;
  payload: DigestPayload;
  dailyMinutes: number;
  dismissed: boolean;
  dismissedAt: string | null;
  createdAt: string;
  updatedAt: string;
}

const workspacePath = (workspaceId: string) =>
  `/workspaces/${encodeURIComponent(workspaceId)}`;

/** Mirror the server's weekly-hours -> daily-minutes default (clamped 5–240). */
export function deriveDailyStudyMinutes(studyHours: number): number {
  const raw = Number.isFinite(studyHours) ? studyHours : 4;
  return Math.max(5, Math.min(240, Math.round((raw * 60) / 7)));
}

export function createStudyPlan(
  workspaceId: string,
  availableMinutes?: number,
): Promise<StudyPlan> {
  return apiFetch<StudyPlan>(`${workspacePath(workspaceId)}/study-plans`, {
    method: "POST",
    body: JSON.stringify(
      availableMinutes === undefined ? {} : { availableMinutes },
    ),
  });
}

export function getLatestStudyPlan(workspaceId: string): Promise<StudyPlan> {
  return apiFetch<StudyPlan>(
    `${workspacePath(workspaceId)}/study-plans/latest`,
  );
}

export function updateStudyPlan(
  workspaceId: string,
  planId: string,
  completed: boolean,
): Promise<StudyPlan> {
  return apiFetch<StudyPlan>(
    `${workspacePath(workspaceId)}/study-plans/${encodeURIComponent(planId)}`,
    {
      method: "PATCH",
      body: JSON.stringify({ completed }),
    },
  );
}

export function updateStudyPlanItem(
  workspaceId: string,
  planId: string,
  itemId: string,
  completed: boolean,
): Promise<StudyPlan> {
  return apiFetch<StudyPlan>(
    `${workspacePath(workspaceId)}/study-plans/${encodeURIComponent(planId)}/items/${encodeURIComponent(itemId)}`,
    {
      method: "PATCH",
      body: JSON.stringify({ completed }),
    },
  );
}

export function getTodayDigest(workspaceId: string): Promise<DailyDigest> {
  return apiFetch<DailyDigest>(`${workspacePath(workspaceId)}/digest/today`);
}

export function dismissTodayDigest(workspaceId: string): Promise<DailyDigest> {
  return apiFetch<DailyDigest>(
    `${workspacePath(workspaceId)}/digest/today/dismiss`,
    { method: "POST" },
  );
}
