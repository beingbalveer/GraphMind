/**
 * Learning stats, activity, flashcard review, and streak freeze API client.
 *
 * Mirrors `apps/api/src/schemas/learning_stats.py` (camelCase JSON contract).
 * Every call is scoped to an authenticated workspace.
 */

import { apiClient } from "./apiClient";

export type LearningActivityType =
  | "node_explored"
  | "flashcard_reviewed"
  | "quiz_completed";

export type FlashcardRating = "got_it" | "almost" | "review_again";
export type StreakState = "active" | "at_risk" | "frozen" | "broken";

export interface LearningActivityInput {
  eventType: LearningActivityType;
  subjectId?: string | null;
  metadata?: Record<string, unknown>;
}

export interface LearningActivityResponse {
  id: string;
  workspaceId: string;
  userId: string;
  eventType: LearningActivityType;
  subjectId: string | null;
  activityDate: string;
  metadata: Record<string, unknown>;
  createdAt: string;
}

export interface FlashcardReviewResponse {
  id: string;
  flashcardId: string;
  workspaceId: string;
  userId: string;
  dueAt: string;
  intervalDays: number;
  easeFactor: number;
  reviewCount: number;
  lastRating: FlashcardRating;
  lastReviewedAt: string;
}

export interface TodaySessionSummary {
  date: string;
  topicsCovered: number;
  questionsAsked: number;
  flashcardsReviewed: number;
  quizzesCompleted: number;
  totalActions: number;
  isActive: boolean;
}

export interface ConsistencyDay {
  date: string;
  count: number;
  level: number;
  isToday: boolean;
  isFuture: boolean;
}

export interface ConsistencyWeek {
  weekStart: string;
  days: ConsistencyDay[];
}

export interface ConsistencyGrid {
  weeks: ConsistencyWeek[];
  totalActiveDays: number;
  windowStart: string;
  windowEnd: string;
}

export interface MasteryMovementConcept {
  conceptId: string;
  name: string;
  masteryLevel: string;
  confidenceScore: number;
  lastReviewedAt: string;
}

export interface MasteryMovementSummary {
  weekStart: string;
  weekEnd: string;
  quizzed: number;
  mastered: number;
  concepts: MasteryMovementConcept[];
}

export interface DueReviewSummary {
  due: number;
  overdue: number;
}

export interface StreakStatus {
  current: number;
  longest: number;
  state: StreakState;
  lastQualifyingDate: string | null;
  freezeUsedThisWeek: boolean;
  canUseFreeze: boolean;
  freezeTargetDate: string | null;
  lastFreezeDate: string | null;
}

export interface LearningStatsDashboard {
  workspaceId: string;
  generatedAt: string;
  today: TodaySessionSummary;
  consistency: ConsistencyGrid;
  masteryMovement: MasteryMovementSummary;
  dueReviews: DueReviewSummary;
  streak: StreakStatus;
}

const basePath = (workspaceId: string) =>
  `/workspaces/${encodeURIComponent(workspaceId)}/learning-stats`;

export function getLearningStatsDashboard(
  workspaceId: string,
): Promise<LearningStatsDashboard> {
  return apiClient.get<LearningStatsDashboard>(`${basePath(workspaceId)}/dashboard`);
}

export function recordLearningActivity(
  workspaceId: string,
  input: LearningActivityInput,
): Promise<LearningActivityResponse> {
  return apiClient.post<LearningActivityResponse>(
    `${basePath(workspaceId)}/activity`,
    input,
  );
}

export function recordFlashcardReview(
  workspaceId: string,
  flashcardId: string,
  rating: FlashcardRating,
): Promise<FlashcardReviewResponse> {
  return apiClient.post<FlashcardReviewResponse>(
    `${basePath(workspaceId)}/flashcards/${encodeURIComponent(flashcardId)}/reviews`,
    { rating },
  );
}

export function applyLearningStreakFreeze(
  workspaceId: string,
  date?: string,
): Promise<StreakStatus> {
  return apiClient.post<StreakStatus>(
    `${basePath(workspaceId)}/streak/freeze`,
    date ? { date } : {},
  );
}
