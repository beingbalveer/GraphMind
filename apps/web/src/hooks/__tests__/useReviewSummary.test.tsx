import { act, renderHook, waitFor } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { useReviewSummary } from "@/hooks/useReviewSummary";
import {
  getDecayAlerts,
  getReviewSummary,
  REVIEW_UPDATED_EVENT,
} from "@/lib/reviewApi";

vi.mock("@/lib/reviewApi", async (importOriginal) => {
  const actual = await importOriginal<typeof import("@/lib/reviewApi")>();
  return {
    ...actual,
    getReviewSummary: vi.fn(),
    getDecayAlerts: vi.fn(),
  };
});

const summary = {
  workspaceId: "ws-1",
  dueToday: 2,
  overdue: 1,
  totalCards: 5,
  reviewedToday: 1,
  totalReviews: 4,
  atRisk: 1,
  nextDueAt: null,
  asOf: "2026-12-15T12:00:00Z",
};

const alertsResponse = {
  workspaceId: "ws-1",
  threshold: 0.7,
  staleDays: 14,
  asOf: "2026-12-15T12:00:00Z",
  alerts: [
    {
      nodeId: "node-1",
      chatId: "chat-1",
      excerpt: "Closures",
      minRetrievability: 0.55,
      daysSinceReview: 18,
      dueCards: 1,
      totalCards: 2,
      atRiskCards: 1,
      topicIds: ["topic-1"],
      flashcardIds: ["card-1"],
      isStale: true,
      belowThreshold: true,
      lastReviewAt: "2026-11-27T12:00:00Z",
    },
  ],
};

describe("useReviewSummary", () => {
  beforeEach(() => {
    vi.clearAllMocks();
    vi.mocked(getReviewSummary).mockResolvedValue(summary as never);
    vi.mocked(getDecayAlerts).mockResolvedValue(alertsResponse as never);
  });

  it("loads summary and decay alerts for the workspace", async () => {
    const { result } = renderHook(() => useReviewSummary("ws-1"));
    await waitFor(() => expect(result.current.summary?.dueToday).toBe(2));
    expect(result.current.alerts).toHaveLength(1);
    expect(getReviewSummary).toHaveBeenCalledWith("ws-1");
    expect(getDecayAlerts).toHaveBeenCalledWith("ws-1");
    expect(result.current.error).toBeNull();
  });

  it("refreshes on the review-schedule-updated event", async () => {
    const { result } = renderHook(() => useReviewSummary("ws-1"));
    await waitFor(() => expect(getReviewSummary).toHaveBeenCalledTimes(1));
    vi.mocked(getReviewSummary).mockResolvedValueOnce({
      ...summary,
      dueToday: 1,
    } as never);
    await act(async () => {
      window.dispatchEvent(new Event(REVIEW_UPDATED_EVENT));
    });
    await waitFor(() => expect(result.current.summary?.dueToday).toBe(1));
    expect(getReviewSummary).toHaveBeenCalledTimes(2);
  });

  it("does not fetch without a workspace and ignores malformed payloads", async () => {
    const { result, rerender } = renderHook(
      ({ wsId }: { wsId: string | null }) => useReviewSummary(wsId),
      { initialProps: { wsId: null as string | null } }
    );
    await waitFor(() => expect(result.current.isLoading).toBe(false));
    expect(getReviewSummary).not.toHaveBeenCalled();
    expect(result.current.summary).toBeNull();

    vi.mocked(getReviewSummary).mockResolvedValueOnce(null as never);
    rerender({ wsId: "ws-2" });
    await waitFor(() => expect(getReviewSummary).toHaveBeenCalledWith("ws-2"));
    await waitFor(() => expect(result.current.summary).toBeNull());
  });

  it("reports load failures without throwing", async () => {
    vi.mocked(getReviewSummary).mockRejectedValueOnce(new Error("Offline"));
    vi.mocked(getDecayAlerts).mockRejectedValueOnce(new Error("Offline"));
    const { result } = renderHook(() => useReviewSummary("ws-err"));
    await waitFor(() => expect(result.current.error).toBe("Offline"));
    expect(result.current.summary).toBeNull();
    expect(result.current.alerts).toEqual([]);
  });
});
