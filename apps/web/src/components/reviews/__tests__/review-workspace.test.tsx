import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";
import type { ReviewQueueCard, ReviewQueueResponse } from "@graphmind/shared";
import { ApiError } from "@/lib/apiClient";
import {
  getReviewQueue,
  gradeReviewCard,
  notifyReviewUpdated,
} from "@/lib/reviewApi";
import { ReviewWorkspaceView } from "../ReviewWorkspaceView";

const push = vi.hoisted(() => vi.fn());
vi.mock("next/navigation", () => ({
  useRouter: () => ({ push }),
}));

vi.mock("@/lib/reviewApi", () => ({
  getReviewQueue: vi.fn(),
  gradeReviewCard: vi.fn(),
  notifyReviewUpdated: vi.fn(),
}));

const summaryState = vi.hoisted(() => ({
  summary: {
    workspaceId: "ws-1",
    dueToday: 2,
    overdue: 0,
    totalCards: 2,
    reviewedToday: 0,
    totalReviews: 0,
    atRisk: 0,
    nextDueAt: null,
    asOf: "2026-12-15T12:00:00Z",
  },
}));

vi.mock("@/hooks/useReviewSummary", () => ({
  useReviewSummary: () => ({
    summary: summaryState.summary,
    alerts: [],
    isLoading: false,
    error: null,
    refresh: vi.fn(),
  }),
}));

const makeCard = (
  id: string,
  question: string,
  overrides: Partial<ReviewQueueCard> = {}
): ReviewQueueCard => ({
  id,
  workspaceId: "ws-1",
  sourceNodeId: "node-1",
  chatId: "chat-1",
  sourceExcerpt: "WAL writes changes before data pages.",
  question,
  answer: `Answer for ${id}`,
  position: 0,
  createdAt: "2026-12-15T00:00:00Z",
  updatedAt: "2026-12-15T00:00:00Z",
  isNew: true,
  isDue: true,
  overdueDays: 0,
  dueAt: null,
  schedule: null,
  ...overrides,
});

const queueResponse = (items: ReviewQueueCard[]): ReviewQueueResponse => ({
  workspaceId: "ws-1",
  items,
  total: items.length,
  limit: 100,
  offset: 0,
  dueToday: items.length,
  overdue: items.filter((card) => card.overdueDays > 0).length,
  asOf: "2026-12-15T12:00:00Z",
});

const gradeResponse = (cardId: string, rating: string) => ({
  workspaceId: "ws-1",
  flashcardId: cardId,
  rating,
  reviewedAt: "2026-12-15T12:00:00Z",
  nextDueAt: "2026-12-18T12:00:00Z",
  intervalDays: 3.2,
  elapsedDays: 0,
  retrievabilityAtReview: 1,
  schedule: {
    flashcardId: cardId,
    difficulty: 5.1,
    stability: 3.2,
    retrievability: 1,
    dueAt: "2026-12-18T12:00:00Z",
    lastReviewAt: "2026-12-15T12:00:00Z",
    reps: 1,
    lapses: 0,
    state: "review",
    elapsedDays: 0,
    scheduledDays: 3.2,
  },
});

describe("ReviewWorkspaceView", () => {
  beforeEach(() => {
    vi.clearAllMocks();
    summaryState.summary = {
      workspaceId: "ws-1",
      dueToday: 2,
      overdue: 0,
      totalCards: 2,
      reviewedToday: 0,
      totalReviews: 0,
      atRisk: 0,
      nextDueAt: null,
      asOf: "2026-12-15T12:00:00Z",
    };
    vi.mocked(getReviewQueue).mockResolvedValue(
      queueResponse([
        makeCard("card-1", "What is WAL?"),
        makeCard("card-2", "What is MVCC?"),
      ])
    );
    vi.mocked(gradeReviewCard).mockImplementation(
      async (_workspaceId, cardId, rating) =>
        gradeResponse(cardId, rating) as never
    );
  });

  it("loads due cards, reveals an answer, grades it and advances to the next card", async () => {
    render(<ReviewWorkspaceView workspaceId="ws-1" />);
    expect(await screen.findByText("What is WAL?")).toBeVisible();
    expect(screen.queryByText("Answer for card-1")).not.toBeInTheDocument();

    fireEvent.click(screen.getByRole("button", { name: /show answer/i }));
    expect(screen.getByText("Answer for card-1")).toBeVisible();
    expect(screen.getByText("WAL writes changes before data pages.")).toBeVisible();

    fireEvent.click(screen.getByRole("button", { name: /^Good/ }));
    await waitFor(() =>
      expect(gradeReviewCard).toHaveBeenCalledWith("ws-1", "card-1", "good")
    );
    expect(await screen.findByText("What is MVCC?")).toBeVisible();
    expect(screen.queryByText("What is WAL?")).not.toBeInTheDocument();
    expect(notifyReviewUpdated).toHaveBeenCalled();
    expect(screen.getByRole("status")).toHaveTextContent(/Rated good/);
  });

  it("supports Space/Enter reveal and 1-4 grading shortcuts while ignoring typing", async () => {
    vi.mocked(getReviewQueue).mockResolvedValue(
      queueResponse([makeCard("card-1", "What is WAL?")])
    );
    render(<ReviewWorkspaceView workspaceId="ws-1" />);
    await screen.findByText("What is WAL?");

    await waitFor(() => {
      if (!screen.queryByText("Answer for card-1")) {
        fireEvent.keyDown(window, { key: " " });
      }
      expect(screen.getByText("Answer for card-1")).toBeVisible();
    });

    const input = document.createElement("input");
    document.body.appendChild(input);
    input.focus();
    fireEvent.keyDown(input, { key: "3" });
    expect(gradeReviewCard).not.toHaveBeenCalled();

    input.blur();
    input.remove();
    fireEvent.keyDown(window, { key: "1" });
    await waitFor(() =>
      expect(gradeReviewCard).toHaveBeenCalledWith("ws-1", "card-1", "again")
    );
  });

  it("handles viewer 403 grading errors and disables grade controls", async () => {
    vi.mocked(getReviewQueue).mockResolvedValue(
      queueResponse([makeCard("card-1", "What is WAL?")])
    );
    vi.mocked(gradeReviewCard).mockRejectedValueOnce(
      new ApiError(403, "Viewer role does not have permission")
    );
    render(<ReviewWorkspaceView workspaceId="ws-1" />);
    await screen.findByText("What is WAL?");
    fireEvent.click(screen.getByRole("button", { name: /show answer/i }));
    fireEvent.click(screen.getByRole("button", { name: /^Again/ }));
    expect(await screen.findByText(/Viewer access/)).toBeVisible();
    expect(screen.getByRole("button", { name: /^Again/ })).toBeDisabled();
    expect(screen.getByRole("button", { name: /^Easy/ })).toBeDisabled();
    expect(screen.getByText("What is WAL?")).toBeVisible();
  });

  it("shows an actionable error when the queue fails to load and retries", async () => {
    vi.mocked(getReviewQueue)
      .mockRejectedValueOnce(new Error("Queue offline"))
      .mockResolvedValueOnce(queueResponse([makeCard("card-1", "What is WAL?")]));
    render(<ReviewWorkspaceView workspaceId="ws-1" />);
    expect(await screen.findByText("Could not load the review queue")).toBeVisible();
    fireEvent.click(screen.getByRole("button", { name: "Retry" }));
    expect(await screen.findByText("What is WAL?")).toBeVisible();
  });

  it("shows overdue badge and an all-caught-up empty state", async () => {
    vi.mocked(getReviewQueue).mockResolvedValueOnce(
      queueResponse([
        makeCard("card-1", "Overdue card?", { isNew: false, overdueDays: 2.4 }),
      ])
    );
    const { unmount } = render(<ReviewWorkspaceView workspaceId="ws-1" />);
    expect(await screen.findByText("Overdue card?")).toBeVisible();
    expect(screen.getByText("Overdue by 2 days")).toBeVisible();
    expect(screen.queryByText("New card")).not.toBeInTheDocument();
    unmount();

    vi.mocked(getReviewQueue).mockResolvedValueOnce(queueResponse([]));
    render(<ReviewWorkspaceView workspaceId="ws-1" />);
    expect(
      await screen.findByRole("heading", { name: "All caught up" })
    ).toBeVisible();
    expect(screen.queryByTestId("review-card")).not.toBeInTheDocument();
  });

  it("navigates to the source canvas node from the revealed card", async () => {
    vi.mocked(getReviewQueue).mockResolvedValue(
      queueResponse([makeCard("card-1", "What is WAL?")])
    );
    render(<ReviewWorkspaceView workspaceId="ws-1" />);
    await screen.findByText("What is WAL?");
    fireEvent.click(screen.getByRole("button", { name: /show answer/i }));
    const source = screen.getByRole("button", { name: "Open source" });
    fireEvent.click(source);
    expect(push).toHaveBeenCalledWith(
      "/w/ws-1/chat/chat-1/canvas?node=node-1"
    );
  });
});
