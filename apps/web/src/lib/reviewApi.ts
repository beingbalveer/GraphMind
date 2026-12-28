import type {
  DecayAlertsResponse,
  ReviewGradeResponse,
  ReviewQueueResponse,
  ReviewRating,
  ReviewStats,
  ReviewSummary,
} from "@graphmind/shared";
import { apiFetch } from "./apiClient";

export const REVIEW_UPDATED_EVENT = "review-schedule-updated";

/** Notify sidebar counts and review surfaces that persisted schedules changed. */
export function notifyReviewUpdated(): void {
  if (typeof window !== "undefined") {
    window.dispatchEvent(new Event(REVIEW_UPDATED_EVENT));
  }
}

const basePath = (workspaceId: string) =>
  `/workspaces/${encodeURIComponent(workspaceId)}/reviews`;

const workspacePath = (workspaceId: string) => basePath(workspaceId);

export const getReviewSummary = (
  workspaceId: string,
  options?: { threshold?: number; staleDays?: number }
) => {
  const params = new URLSearchParams();
  if (options?.threshold !== undefined) {
    params.set("threshold", String(options.threshold));
  }
  if (options?.staleDays !== undefined) {
    params.set("staleDays", String(options.staleDays));
  }
  const query = params.toString();
  return apiFetch<ReviewSummary>(
    `${workspacePath(workspaceId)}/summary${query ? `?${query}` : ""}`
  );
};

export const getReviewQueue = (
  workspaceId: string,
  options?: { limit?: number; offset?: number }
) => {
  const params = new URLSearchParams();
  if (options?.limit !== undefined) params.set("limit", String(options.limit));
  if (options?.offset !== undefined) params.set("offset", String(options.offset));
  const query = params.toString();
  return apiFetch<ReviewQueueResponse>(
    `${workspacePath(workspaceId)}/queue${query ? `?${query}` : ""}`
  );
};

export const gradeReviewCard = (
  workspaceId: string,
  flashcardId: string,
  rating: ReviewRating
) =>
  apiFetch<ReviewGradeResponse>(
    `${workspacePath(workspaceId)}/cards/${encodeURIComponent(flashcardId)}/grade`,
    { method: "POST", body: JSON.stringify({ rating }) }
  );

export const getReviewStats = (workspaceId: string) =>
  apiFetch<ReviewStats>(`${workspacePath(workspaceId)}/stats`);

export const getDecayAlerts = (
  workspaceId: string,
  options?: { threshold?: number; staleDays?: number }
) => {
  const params = new URLSearchParams();
  if (options?.threshold !== undefined) {
    params.set("threshold", String(options.threshold));
  }
  if (options?.staleDays !== undefined) {
    params.set("staleDays", String(options.staleDays));
  }
  const query = params.toString();
  return apiFetch<DecayAlertsResponse>(
    `${workspacePath(workspaceId)}/decay-alerts${query ? `?${query}` : ""}`
  );
};
