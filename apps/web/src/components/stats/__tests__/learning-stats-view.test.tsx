import { readFileSync } from "node:fs";
import path from "node:path";
import React from "react";
import { render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { beforeEach, describe, expect, it, vi } from "vitest";

import { LearningStatsView } from "../LearningStatsView";
import { StatsHeader } from "@/components/layout/StatsHeader";
import * as learningStatsApi from "@/lib/learningStatsApi";
import type {
  LearningStatsDashboard,
  StreakState,
} from "@/lib/learningStatsApi";

vi.mock("@/lib/learningStatsApi", () => ({
  getLearningStatsDashboard: vi.fn(),
  applyLearningStreakFreeze: vi.fn(),
  recordLearningActivity: vi.fn(),
  recordFlashcardReview: vi.fn(),
}));

function makeDashboard(
  overrides: {
    streakState?: StreakState;
    canUseFreeze?: boolean;
    freezeUsedThisWeek?: boolean;
    empty?: boolean;
  } = {},
): LearningStatsDashboard {
  const empty = overrides.empty ?? false;
  const streakState = overrides.streakState ?? (empty ? "broken" : "active");
  return {
    workspaceId: "ws-1",
    generatedAt: "2026-12-15T12:00:00Z",
    today: {
      date: "2026-12-15",
      topicsCovered: empty ? 0 : 2,
      questionsAsked: empty ? 0 : 3,
      flashcardsReviewed: empty ? 0 : 1,
      quizzesCompleted: empty ? 0 : 1,
      totalActions: empty ? 0 : 3,
      isActive: !empty,
    },
    consistency: {
      windowStart: "2026-09-28",
      windowEnd: "2026-12-20",
      totalActiveDays: empty ? 0 : 2,
      weeks: [
        {
          weekStart: "2026-12-14",
          days: [
            {
              date: "2026-12-14",
              count: 1,
              level: 1,
              isToday: false,
              isFuture: false,
            },
            {
              date: "2026-12-15",
              count: 3,
              level: 3,
              isToday: true,
              isFuture: false,
            },
            ...Array.from({ length: 5 }, (_, index) => ({
              date: `2026-12-${16 + index}`,
              count: 0,
              level: 0,
              isToday: false,
              isFuture: true,
            })),
          ],
        },
      ],
    },
    masteryMovement: {
      weekStart: "2026-12-14",
      weekEnd: "2026-12-20",
      quizzed: empty ? 0 : 1,
      mastered: empty ? 0 : 1,
      concepts: empty
        ? []
        : [
            {
              conceptId: "c-1",
              name: "Vector Embeddings",
              masteryLevel: "mastered",
              confidenceScore: 1,
              lastReviewedAt: "2026-12-15T10:00:00Z",
            },
            {
              conceptId: "c-2",
              name: "Attention Masks",
              masteryLevel: "quizzed",
              confidenceScore: 0.5,
              lastReviewedAt: "2026-12-14T10:00:00Z",
            },
          ],
    },
    dueReviews: {
      due: empty ? 0 : 4,
      overdue: empty ? 0 : 1,
    },
    streak: {
      current: empty ? 0 : 3,
      longest: empty ? 0 : 5,
      state: streakState,
      lastQualifyingDate: empty ? null : "2026-12-15",
      freezeUsedThisWeek: overrides.freezeUsedThisWeek ?? false,
      canUseFreeze: overrides.canUseFreeze ?? false,
      freezeTargetDate: overrides.canUseFreeze ? "2026-12-14" : null,
      lastFreezeDate: overrides.freezeUsedThisWeek ? "2026-12-14" : null,
    },
  };
}

describe("LearningStatsView", () => {
  beforeEach(() => {
    vi.clearAllMocks();
  });

  it("renders persisted today, consistency, mastery, due review and streak metrics", async () => {
    vi.mocked(learningStatsApi.getLearningStatsDashboard).mockResolvedValueOnce(
      makeDashboard(),
    );

    render(<LearningStatsView workspaceId="ws-1" />);

    expect(screen.getByRole("status")).toHaveTextContent("Loading learning stats");

    await waitFor(() => {
      expect(screen.getByText("Today's session")).toBeInTheDocument();
    });

    expect(learningStatsApi.getLearningStatsDashboard).toHaveBeenCalledWith("ws-1");
    expect(screen.getByText("Topics covered").nextElementSibling).toHaveTextContent("2");
    expect(screen.getByText("Questions asked").nextElementSibling).toHaveTextContent("3");
    expect(screen.getByText("Flashcards reviewed").nextElementSibling).toHaveTextContent("1");
    expect(screen.getByText("Quizzes completed").nextElementSibling).toHaveTextContent("1");
    expect(screen.getByText("Active")).toBeInTheDocument();
    expect(screen.getByText("days current").previousElementSibling).toHaveTextContent(
      "3",
    );
    expect(screen.getByText("Longest: 5")).toBeInTheDocument();
    expect(screen.getByText("Vector Embeddings")).toBeInTheDocument();
    expect(screen.getByText("Attention Masks")).toBeInTheDocument();
    expect(screen.getByText("Due now").nextElementSibling).toHaveTextContent("4");
    expect(screen.getByText("Overdue").nextElementSibling).toHaveTextContent("1");

    const chart = screen.getByRole("img", {
      name: /12-week learning activity chart: 2 active days and 4 actions recorded/i,
    });
    expect(chart).toBeInTheDocument();
    expect(screen.getByTestId("consistency-cell-2026-12-15")).toHaveAttribute(
      "title",
      "Dec 15, 2026: 3 activities (today)",
    );
    expect(screen.getByTestId("consistency-cell-2026-12-15")).toHaveAttribute(
      "data-level",
      "3",
    );
    const table = screen.getByRole("table", {
      name: /weekly consistency summary/i,
    });
    expect(table).toBeInTheDocument();
    expect(screen.getByText("2 active days in 12 weeks")).toBeInTheDocument();
    expect(screen.queryByText("No learning activity yet")).not.toBeInTheDocument();
  });

  it("shows an honest empty state with zero persisted metrics", async () => {
    vi.mocked(learningStatsApi.getLearningStatsDashboard).mockResolvedValueOnce(
      makeDashboard({ empty: true }),
    );

    render(<LearningStatsView workspaceId="ws-1" />);

    await waitFor(() => {
      expect(screen.getByText("No learning activity yet")).toBeInTheDocument();
    });
    expect(
      screen.getByText("No qualifying learning action recorded today yet."),
    ).toBeInTheDocument();
    expect(screen.getByText("Broken")).toBeInTheDocument();
    expect(
      screen.getByText(
        "No concepts moved to quizzed or mastered from recorded quiz feedback this week yet.",
      ),
    ).toBeInTheDocument();
    expect(screen.getByRole("img", { name: /0 active days/i })).toBeInTheDocument();
    expect(
      screen.getByRole("button", { name: /streak freeze unavailable/i }),
    ).toBeDisabled();
  });

  it.each([
    ["active", "Active"],
    ["at_risk", "At risk"],
    ["frozen", "Frozen"],
    ["broken", "Broken"],
  ] as const)("renders the %s streak state with text label", async (state, label) => {
    vi.mocked(learningStatsApi.getLearningStatsDashboard).mockResolvedValueOnce(
      makeDashboard({ streakState: state }),
    );
    const { unmount } = render(<LearningStatsView workspaceId="ws-1" />);
    await waitFor(() => {
      expect(screen.getByText(label)).toBeInTheDocument();
    });
    if (state === "at_risk") {
      expect(
        screen.getByText(/One action today keeps your streak alive/i),
      ).toBeInTheDocument();
    }
    if (state === "frozen") {
      expect(
        screen.getByText(/weekly streak freeze protected a missed day/i),
      ).toBeInTheDocument();
    }
    unmount();
  });

  it("uses a weekly freeze once and reflects the frozen state", async () => {
    const user = userEvent.setup();
    vi.mocked(learningStatsApi.getLearningStatsDashboard).mockResolvedValueOnce(
      makeDashboard({ streakState: "broken", canUseFreeze: true }),
    );
    vi.mocked(learningStatsApi.applyLearningStreakFreeze).mockResolvedValueOnce({
      current: 2,
      longest: 2,
      state: "frozen",
      lastQualifyingDate: "2026-12-13",
      freezeUsedThisWeek: true,
      canUseFreeze: false,
      freezeTargetDate: null,
      lastFreezeDate: "2026-12-14",
    });

    render(<LearningStatsView workspaceId="ws-1" />);

    const freezeButton = await screen.findByRole("button", {
      name: /use streak freeze/i,
    });
    expect(freezeButton).toBeEnabled();
    await user.click(freezeButton);

    await waitFor(() => {
      expect(learningStatsApi.applyLearningStreakFreeze).toHaveBeenCalledWith("ws-1");
    });
    expect(screen.getByText("Frozen")).toBeInTheDocument();
    expect(screen.getByText("days current").previousElementSibling).toHaveTextContent(
      "2",
    );
    expect(
      screen.getByRole("button", { name: /freeze used this week/i }),
    ).toBeDisabled();
  });

  it("surfaces a failed second freeze attempt without faking success", async () => {
    const user = userEvent.setup();
    vi.mocked(learningStatsApi.getLearningStatsDashboard).mockResolvedValueOnce(
      makeDashboard({ streakState: "broken", canUseFreeze: true }),
    );
    vi.mocked(learningStatsApi.applyLearningStreakFreeze).mockRejectedValueOnce(
      new Error("A streak freeze has already been used this week"),
    );

    render(<LearningStatsView workspaceId="ws-1" />);

    await user.click(
      await screen.findByRole("button", { name: /use streak freeze/i }),
    );

    await waitFor(() => {
      expect(screen.getByText("Could not use streak freeze")).toBeInTheDocument();
    });
    expect(
      screen.getByText("A streak freeze has already been used this week"),
    ).toBeInTheDocument();
    expect(screen.getByText("Broken")).toBeInTheDocument();
  });

  it("shows an error state with working retry", async () => {
    const user = userEvent.setup();
    vi.mocked(learningStatsApi.getLearningStatsDashboard)
      .mockRejectedValueOnce(new Error("Network down"))
      .mockResolvedValueOnce(makeDashboard());

    render(<LearningStatsView workspaceId="ws-1" />);

    await waitFor(() => {
      expect(screen.getByText("Could not load learning stats")).toBeInTheDocument();
    });
    expect(screen.getByText("Network down")).toBeInTheDocument();
    await user.click(screen.getByRole("button", { name: /retry/i }));
    await waitFor(() => {
      expect(screen.getByText("Today's session")).toBeInTheDocument();
    });
    expect(learningStatsApi.getLearningStatsDashboard).toHaveBeenCalledTimes(2);
  });

  it("keeps stats surfaces on shared primitives and semantic tokens", () => {
    const files = [
      "src/components/stats/LearningStatsView.tsx",
      "src/components/layout/StatsHeader.tsx",
    ];
    for (const file of files) {
      const content = readFileSync(path.resolve(process.cwd(), file), "utf8");
      expect(content, `${file} must not use raw <button>`).not.toMatch(/<button\s/);
      expect(content, `${file} must not use hardcoded palette colors`).not.toMatch(
        /\b(?:bg|text|border|ring)-(?:white|black|zinc|slate|gray)-/,
      );
    }
  });
});

describe("StatsHeader", () => {
  it("shows title, toggles navigation and invokes back navigation", async () => {
    const user = userEvent.setup();
    const onToggleSidebar = vi.fn();
    const onBack = vi.fn();
    render(
      <StatsHeader
        isSidebarOpen={false}
        onToggleSidebar={onToggleSidebar}
        onBack={onBack}
        backLabel="Back to chat"
      />,
    );

    expect(screen.getByText("Learning Stats")).toBeInTheDocument();
    await user.click(screen.getByRole("button", { name: /open navigation/i }));
    expect(onToggleSidebar).toHaveBeenCalledOnce();
    await user.click(screen.getByRole("button", { name: /back to chat/i }));
    expect(onBack).toHaveBeenCalledOnce();
  });
});
