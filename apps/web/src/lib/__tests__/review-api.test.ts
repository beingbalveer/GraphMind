import { afterEach, describe, expect, it, vi } from "vitest";
import { ApiError } from "../apiClient";
import {
  getDecayAlerts,
  getReviewQueue,
  getReviewStats,
  getReviewSummary,
  gradeReviewCard,
  notifyReviewUpdated,
  REVIEW_UPDATED_EVENT,
} from "../reviewApi";

describe("reviewApi", () => {
  const originalFetch = global.fetch;

  afterEach(() => {
    global.fetch = originalFetch;
    vi.restoreAllMocks();
  });

  const mockJson = (body: unknown, status = 200) => {
    global.fetch = vi.fn().mockResolvedValue({
      ok: status < 400,
      status,
      statusText: "OK",
      json: async () => body,
    });
  };

  it("loads the summary and decay alerts with optional query parameters", async () => {
    mockJson({ workspaceId: "ws_1", dueToday: 2 });
    await getReviewSummary("ws_1");
    expect(global.fetch).toHaveBeenCalledWith(
      "/api/v1/workspaces/ws_1/reviews/summary",
      expect.objectContaining({ credentials: "include" })
    );

    mockJson({ workspaceId: "ws_1", alerts: [] });
    await getDecayAlerts("ws_1", { threshold: 0.6, staleDays: 21 });
    expect(global.fetch).toHaveBeenCalledWith(
      "/api/v1/workspaces/ws_1/reviews/decay-alerts?threshold=0.6&staleDays=21",
      expect.objectContaining({ credentials: "include" })
    );
  });

  it("loads the paginated queue and stats", async () => {
    mockJson({ workspaceId: "ws_1", items: [], total: 0 });
    await getReviewQueue("ws_1", { limit: 25, offset: 50 });
    expect(global.fetch).toHaveBeenCalledWith(
      "/api/v1/workspaces/ws_1/reviews/queue?limit=25&offset=50",
      expect.objectContaining({ credentials: "include" })
    );

    mockJson({ workspaceId: "ws_1", totalCards: 0 });
    await getReviewStats("ws_1");
    expect(global.fetch).toHaveBeenCalledWith(
      "/api/v1/workspaces/ws_1/reviews/stats",
      expect.objectContaining({ credentials: "include" })
    );
  });

  it("grades a card with an encoded id and JSON rating body", async () => {
    mockJson({ flashcardId: "card/1", rating: "good" });
    await gradeReviewCard("ws_1", "card/1", "good");
    expect(global.fetch).toHaveBeenCalledWith(
      "/api/v1/workspaces/ws_1/reviews/cards/card%2F1/grade",
      expect.objectContaining({
        method: "POST",
        body: JSON.stringify({ rating: "good" }),
      })
    );
  });

  it("surfaces a typed 403 ApiError for viewer grading attempts", async () => {
    mockJson({ detail: "Viewer role does not have permission" }, 403);
    await expect(gradeReviewCard("ws_1", "card_1", "easy")).rejects.toThrow(ApiError);
  });

  it("dispatches the review-schedule-updated event", () => {
    const listener = vi.fn();
    window.addEventListener(REVIEW_UPDATED_EVENT, listener);
    notifyReviewUpdated();
    window.removeEventListener(REVIEW_UPDATED_EVENT, listener);
    expect(listener).toHaveBeenCalledTimes(1);
  });
});
