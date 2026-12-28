import React from "react";
import { readFileSync } from "node:fs";
import path from "node:path";
import { render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { expectNoA11yViolations } from "@/test/a11y";
import type { MobileReviewQueue } from "@/lib/mobileReviewApi";

const pushMock = vi.hoisted(() => vi.fn());
vi.mock("next/navigation", () => ({
  useRouter: () => ({ push: pushMock }),
}));

const loadMobileReviewQueue = vi.hoisted(() => vi.fn());
const gradeMobileReviewCard = vi.hoisted(() => vi.fn());
vi.mock("@/lib/mobileReviewApi", () => ({
  loadMobileReviewQueue,
  gradeMobileReviewCard,
}));

import { MobileReviewView } from "../MobileReviewView";

function queueFixture(overrides: Partial<MobileReviewQueue> = {}): MobileReviewQueue {
  return {
    source: "review-api",
    gradingAvailable: true,
    counts: { due: 2, overdue: 1, total: 4 },
    cards: [
      {
        id: "card-1",
        workspaceId: "ws_1",
        sourceNodeId: "node-1",
        question: "What is a write-ahead log?",
        answer: "An append-only log written before data pages.",
        position: 0,
        dueAt: "2026-12-14T10:00:00.000Z",
        nextReviewAt: "2026-12-14T10:00:00.000Z",
        state: "review",
        intervalDays: 2,
        isDue: true,
        overdueDays: 1,
        sourceExcerpt: "Write-ahead logging improves durability.",
      },
      {
        id: "card-2",
        workspaceId: "ws_1",
        sourceNodeId: "node-2",
        question: "What is an index?",
        answer: "A data structure that speeds lookups.",
        position: 1,
        dueAt: "2026-12-15T11:00:00.000Z",
        nextReviewAt: "2026-12-15T11:00:00.000Z",
        state: "review",
        intervalDays: 1,
        isDue: true,
        overdueDays: 0,
        sourceExcerpt: null,
      },
    ],
    ...overrides,
  };
}

describe("MobileReviewView", () => {
  beforeEach(() => {
    vi.clearAllMocks();
    pushMock.mockReset();
  });

  it("loads persisted review data, reveals answers, and navigates the queue", async () => {
    loadMobileReviewQueue.mockResolvedValue(queueFixture());
    const user = userEvent.setup();

    render(<MobileReviewView workspaceId="ws_1" />);

    expect(screen.getByText("Loading review cards")).toBeInTheDocument();
    expect(await screen.findByText("What is a write-ahead log?")).toBeInTheDocument();
    expect(screen.getByTestId("mobile-review-due-count")).toHaveTextContent("2");
    expect(screen.getByTestId("mobile-review-overdue-count")).toHaveTextContent("1");
    expect(screen.getByTestId("mobile-review-total-count")).toHaveTextContent("4");
    expect(screen.getByText("Card 1 of 2")).toBeInTheDocument();
    expect(screen.getByText("Overdue 1d")).toBeInTheDocument();

    await user.click(screen.getByRole("button", { name: /show answer/i }));
    expect(
      screen.getByText("An append-only log written before data pages."),
    ).toBeInTheDocument();

    await user.click(screen.getByRole("button", { name: /next card/i }));
    expect(screen.getByText("What is an index?")).toBeInTheDocument();
    expect(screen.getByText("Card 2 of 2")).toBeInTheDocument();
    expect(screen.getByRole("button", { name: /next card/i })).toBeDisabled();

    await user.click(screen.getByRole("button", { name: /previous card/i }));
    expect(screen.getByText("What is a write-ahead log?")).toBeInTheDocument();

    await user.click(screen.getByRole("button", { name: /back to workspace/i }));
    expect(pushMock).toHaveBeenCalledWith("/w/ws_1");
    expect(loadMobileReviewQueue).toHaveBeenCalledWith("ws_1");
  });

  it("supports keyboard reveal and grading shortcuts when the review API is available", async () => {
    loadMobileReviewQueue.mockResolvedValue(queueFixture());
    gradeMobileReviewCard.mockResolvedValue({
      flashcardId: "card-1",
      rating: "good",
      nextDueAt: "2026-12-18T10:00:00.000Z",
      intervalDays: 3,
    });

    render(<MobileReviewView workspaceId="ws_1" />);
    await screen.findByText("What is a write-ahead log?");

    window.dispatchEvent(new KeyboardEvent("keydown", { key: " " }));
    expect(
      await screen.findByText("An append-only log written before data pages."),
    ).toBeInTheDocument();

    expect(screen.getByRole("button", { name: "Good (3)" })).toBeInTheDocument();
    window.dispatchEvent(new KeyboardEvent("keydown", { key: "3" }));

    await waitFor(() =>
      expect(gradeMobileReviewCard).toHaveBeenCalledWith("ws_1", "card-1", "good"),
    );
    expect(await screen.findByText(/Rated good/i)).toBeInTheDocument();
    await waitFor(() =>
      expect(screen.getByTestId("mobile-review-due-count")).toHaveTextContent("1"),
    );
    expect(screen.queryByText("What is a write-ahead log?")).not.toBeInTheDocument();
    expect(screen.getByText("What is an index?")).toBeInTheDocument();
  });

  it("hides grading controls and shortcuts when only fallback flashcards exist", async () => {
    loadMobileReviewQueue.mockResolvedValue(
      queueFixture({ source: "flashcards", gradingAvailable: false }),
    );
    const user = userEvent.setup();

    render(<MobileReviewView workspaceId="ws_1" />);
    await screen.findByText("What is a write-ahead log?");
    await user.click(screen.getByRole("button", { name: /show answer/i }));

    expect(screen.queryByRole("button", { name: /good/i })).not.toBeInTheDocument();
    window.dispatchEvent(new KeyboardEvent("keydown", { key: "3" }));
    expect(gradeMobileReviewCard).not.toHaveBeenCalled();
    expect(screen.getByText("Write-ahead logging improves durability.")).toBeInTheDocument();
  });

  it("renders an error state with a working retry", async () => {
    loadMobileReviewQueue
      .mockRejectedValueOnce(new Error("Network unavailable"))
      .mockResolvedValueOnce(queueFixture());
    const user = userEvent.setup();

    render(<MobileReviewView workspaceId="ws_1" />);
    expect(await screen.findByText("Network unavailable")).toBeInTheDocument();

    await user.click(screen.getByRole("button", { name: "Retry" }));
    expect(await screen.findByText("What is a write-ahead log?")).toBeInTheDocument();
    expect(loadMobileReviewQueue).toHaveBeenCalledTimes(2);
  });

  it("renders an empty state when there are no persisted cards", async () => {
    loadMobileReviewQueue.mockResolvedValue(
      queueFixture({
        cards: [],
        counts: { due: 0, overdue: 0, total: 0 },
        gradingAvailable: false,
        source: "flashcards",
      }),
    );

    render(<MobileReviewView workspaceId="ws_1" />);
    expect(await screen.findByText("No review cards yet")).toBeInTheDocument();
    expect(screen.getByTestId("mobile-review-total-count")).toHaveTextContent("0");
  });

  it("passes axe accessibility checks and enforces mobile/touch contract", async () => {
    loadMobileReviewQueue.mockResolvedValue(queueFixture());
    const { container } = render(<MobileReviewView workspaceId="ws_1" />);
    await screen.findByText("What is a write-ahead log?");
    await expectNoA11yViolations(container);

    const source = readFileSync(
      path.resolve(process.cwd(), "src/components/reviews/MobileReviewView.tsx"),
      "utf8",
    );
    expect(source).not.toMatch(/<button\b/);
    expect(source).toContain("min-h-11");
    expect(source).toContain("overflow-x-hidden");
    expect(source).not.toMatch(/\b(?:bg|text|border|ring)-(?:white|zinc|slate|gray)-/);
  });
});
