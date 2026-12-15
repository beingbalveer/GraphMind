import React from "react";
import { render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { ApiError } from "@/lib/apiClient";
import type { DailyDigest, StudyPlan } from "@/lib/plannerApi";

const push = vi.hoisted(() => vi.fn());
vi.mock("next/navigation", () => ({
  useRouter: () => ({ push }),
  usePathname: () => "/w/ws-1/planner",
  useSearchParams: () => new URLSearchParams(),
}));

vi.mock("@/lib/plannerApi", async (importOriginal) => {
  const actual = await importOriginal<typeof import("@/lib/plannerApi")>();
  return {
    ...actual,
    createStudyPlan: vi.fn(),
    getLatestStudyPlan: vi.fn(),
    updateStudyPlan: vi.fn(),
    updateStudyPlanItem: vi.fn(),
    getTodayDigest: vi.fn(),
    dismissTodayDigest: vi.fn(),
  };
});

vi.mock("@/lib/roadmapApi", () => ({
  openTopicSession: vi.fn(),
}));

import {
  createStudyPlan,
  dismissTodayDigest,
  getLatestStudyPlan,
  getTodayDigest,
  updateStudyPlan,
  updateStudyPlanItem,
} from "@/lib/plannerApi";
import { openTopicSession } from "@/lib/roadmapApi";
import { StudyPlannerView } from "@/components/planner/StudyPlannerView";
import { DigestBell, DigestDrawer } from "@/components/planner/DigestDrawer";

function samplePlan(): StudyPlan {
  return {
    id: "plan-1",
    workspaceId: "ws-1",
    availableMinutes: 30,
    totalMinutes: 30,
    completed: false,
    completedAt: null,
    createdAt: "2026-12-15T09:00:00Z",
    updatedAt: "2026-12-15T09:00:00Z",
    items: [
      {
        id: "item-1",
        planId: "plan-1",
        position: 0,
        kind: "review",
        title: "Review concept: Async/Await",
        reason: "Low confidence — review it to strengthen recall.",
        minutes: 5,
        targetKind: "concept",
        targetRef: {
          workspaceId: "ws-1",
          conceptId: "c1",
          nodeId: "node-a",
          chatId: "chat-1",
        },
        completed: false,
        completedAt: null,
      },
      {
        id: "item-2",
        planId: "plan-1",
        position: 1,
        kind: "lesson",
        title: "Revisit: Promises",
        reason: "Recent lesson from “JavaScript Promises”.",
        minutes: 10,
        targetKind: "node",
        targetRef: { workspaceId: "ws-1", nodeId: "node-b", chatId: "chat-1" },
        completed: false,
        completedAt: null,
      },
      {
        id: "item-3",
        planId: "plan-1",
        position: 2,
        kind: "quiz",
        title: "Quick quiz on Event Loop",
        reason: "Check your recall of Event Loop.",
        minutes: 5,
        targetKind: "concept",
        targetRef: { workspaceId: "ws-1", conceptId: "c2" },
        completed: false,
        completedAt: null,
      },
      {
        id: "item-4",
        planId: "plan-1",
        position: 3,
        kind: "concept",
        title: "Explore: Promise.all",
        reason: "Next recommended topic in your roadmap.",
        minutes: 10,
        targetKind: "topic",
        targetRef: {
          workspaceId: "ws-1",
          roadmapId: "roadmap-1",
          topicId: "t1",
        },
        completed: false,
        completedAt: null,
      },
    ],
  };
}

function sampleDigest(): DailyDigest {
  const today = new Date().toISOString().slice(0, 10);
  return {
    id: "digest-1",
    workspaceId: "ws-1",
    digestDate: today,
    dailyMinutes: 34,
    dismissed: false,
    dismissedAt: null,
    createdAt: "2026-12-15T09:00:00Z",
    updatedAt: "2026-12-15T09:00:00Z",
    payload: {
      concepts: [
        {
          conceptId: "c1",
          name: "Async/Await",
          description: "Syntactic sugar over promises.",
          masteryLevel: "explored",
          reason: "Low confidence — review it to strengthen recall.",
          targetRef: {
            workspaceId: "ws-1",
            conceptId: "c1",
            nodeId: "node-a",
            chatId: "chat-1",
          },
        },
        {
          conceptId: "c2",
          name: "Event Loop",
          description: "Schedules and drains queued tasks.",
          masteryLevel: "explored",
          reason: "Not reviewed in over two weeks — due for spaced review.",
          targetRef: { workspaceId: "ws-1", conceptId: "c2" },
        },
        {
          conceptId: "c3",
          name: "Microtasks",
          description: "High priority promise callbacks.",
          masteryLevel: "stale",
          reason: "Not reviewed yet — a short review builds your baseline.",
          targetRef: { workspaceId: "ws-1", conceptId: "c3" },
        },
      ],
      quiz: {
        sourceKind: "flashcard",
        question: "What is a Promise?",
        answer: "A future value from asynchronous work.",
        mode: "choices",
        options: [
          { id: "A", text: "A future value from asynchronous work.", isCorrect: true },
          { id: "B", text: "A CSS selector.", isCorrect: false },
        ],
        targetRef: {
          workspaceId: "ws-1",
          flashcardId: "f1",
          sourceNodeId: "node-a",
          nodeId: "node-a",
          chatId: "chat-1",
        },
      },
      insight: {
        title: "Connect Async/Await and Event Loop",
        body: "Both concepts appear in your notes on “JavaScript Promises”.",
        conceptIds: ["c1", "c2"],
        targetRef: { workspaceId: "ws-1", nodeId: "node-a", chatId: "chat-1" },
      },
    },
  };
}

beforeEach(() => {
  vi.clearAllMocks();
  vi.mocked(getLatestStudyPlan).mockResolvedValue(samplePlan());
  vi.mocked(updateStudyPlanItem).mockImplementation(async (_ws, _plan, itemId, completed) => {
    const plan = samplePlan();
    return {
      ...plan,
      items: plan.items.map((item) =>
        item.id === itemId
          ? {
              ...item,
              completed,
              completedAt: completed ? "2026-12-15T09:05:00Z" : null,
            }
          : item,
      ),
    };
  });
  vi.mocked(updateStudyPlan).mockImplementation(async (_ws, _plan, completed) => ({
    ...samplePlan(),
    completed,
    completedAt: completed ? "2026-12-15T09:06:00Z" : null,
  }));
  vi.mocked(createStudyPlan).mockResolvedValue({
    ...samplePlan(),
    id: "plan-2",
    availableMinutes: 60,
    totalMinutes: 60,
    items: samplePlan().items.map((item) => ({ ...item, minutes: item.minutes * 2 })),
  });
  vi.mocked(openTopicSession).mockResolvedValue({
    id: "lesson-1",
    chatId: "chat-new",
    topicId: "t1",
    revisionId: "rev-1",
    isNew: true,
    lessonStartState: "pending",
    archived: false,
  });
});

describe("StudyPlannerView", () => {
  it("restores the persisted plan, checks off steps, completes the session and resolves real deep links", async () => {
    const user = userEvent.setup({ pointerEventsCheck: 0 });
    render(<StudyPlannerView workspaceId="ws-1" />);

    expect(await screen.findByRole("heading", { name: "30-minute plan" })).toBeVisible();
    expect(screen.getByText(/0 of 4 steps complete/)).toBeVisible();
    expect(screen.getByText("Review concept: Async/Await")).toBeVisible();
    expect(screen.getByText("Revisit: Promises")).toBeVisible();
    expect(screen.getByText("Quick quiz on Event Loop")).toBeVisible();
    expect(screen.getByText("Explore: Promise.all")).toBeVisible();
    expect(
      screen.getByRole("link", { name: "Review concept" }).getAttribute("href"),
    ).toBe("/w/ws-1/chat/chat-1?node=node-a");
    expect(
      screen.getByRole("link", { name: "Open lesson" }).getAttribute("href"),
    ).toBe("/w/ws-1/chat/chat-1?node=node-b");
    expect(
      screen.getByRole("link", { name: "Open quiz" }).getAttribute("href"),
    ).toBe("/w/ws-1");

    await user.click(
      screen.getByRole("button", { name: 'Mark "Review concept: Async/Await" as complete' }),
    );
    await waitFor(() =>
      expect(updateStudyPlanItem).toHaveBeenCalledWith("ws-1", "plan-1", "item-1", true),
    );
    expect(
      await screen.findByRole("button", {
        name: 'Mark "Review concept: Async/Await" as not complete',
      }),
    ).toBeVisible();

    await user.click(screen.getByRole("button", { name: "Start lesson" }));
    await waitFor(() =>
      expect(openTopicSession).toHaveBeenCalledWith("ws-1", "t1", expect.any(String)),
    );
    expect(push).toHaveBeenCalledWith("/w/ws-1/chat/chat-new");

    await user.click(screen.getByRole("button", { name: "Mark session complete" }));
    await waitFor(() => expect(updateStudyPlan).toHaveBeenCalledWith("ws-1", "plan-1", true));
    expect(await screen.findByRole("button", { name: "Reopen session" })).toBeVisible();
    expect(screen.getByText("Completed")).toBeVisible();
  });

  it("regenerates with an explicit minute budget and validates bounds", async () => {
    const user = userEvent.setup({ pointerEventsCheck: 0 });
    render(<StudyPlannerView workspaceId="ws-1" />);
    await screen.findByRole("heading", { name: "30-minute plan" });

    const minutesInput = screen.getByLabelText("Available minutes today");
    await user.clear(minutesInput);
    await user.type(minutesInput, "4");
    await user.click(screen.getByRole("button", { name: "Regenerate plan" }));
    expect(await screen.findByRole("alert")).toHaveTextContent(
      "Enter a whole number of minutes between 5 and 240.",
    );
    expect(createStudyPlan).not.toHaveBeenCalled();

    await user.click(screen.getByRole("button", { name: "60 min" }));
    expect(minutesInput).toHaveValue(60);
    await user.click(screen.getByRole("button", { name: "Regenerate plan" }));
    await waitFor(() => expect(createStudyPlan).toHaveBeenCalledWith("ws-1", 60));
    expect(await screen.findByRole("heading", { name: "60-minute plan" })).toBeVisible();
  });

  it("shows honest empty states and reverts a failed check-off", async () => {
    const user = userEvent.setup({ pointerEventsCheck: 0 });
    vi.mocked(getLatestStudyPlan).mockRejectedValueOnce(
      new ApiError(404, "No study plan has been generated for this workspace yet."),
    );
    render(<StudyPlannerView workspaceId="ws-1" />);
    expect(await screen.findByText("No study plan yet")).toBeVisible();

    vi.mocked(createStudyPlan).mockResolvedValueOnce({
      ...samplePlan(),
      id: "plan-empty",
      items: [],
      totalMinutes: 0,
      availableMinutes: 5,
    });
    await user.click(screen.getByRole("button", { name: "15 min" }));
    await user.click(screen.getByRole("button", { name: "Build my plan" }));
    expect(await screen.findByText("Nothing to study yet")).toBeVisible();

    // Reload a populated plan, then fail a check-off and ensure optimistic state reverts.
    vi.mocked(getLatestStudyPlan).mockResolvedValueOnce(samplePlan());
    vi.mocked(updateStudyPlanItem).mockRejectedValueOnce(new Error("Network unavailable"));
    const { unmount } = render(<StudyPlannerView workspaceId="ws-2" />);
    await screen.findByRole("heading", { name: "30-minute plan" });
    await user.click(
      screen.getByRole("button", { name: 'Mark "Revisit: Promises" as complete' }),
    );
    expect(await screen.findByText("Action failed")).toBeVisible();
    expect(
      screen.getByRole("button", { name: 'Mark "Revisit: Promises" as complete' }),
    ).toBeVisible();
    unmount();
  });
});

describe("DigestBell and DigestDrawer", () => {
  it("loads today's digest, answers the quiz, dismisses idempotently and clears the unread dot", async () => {
    const user = userEvent.setup({ pointerEventsCheck: 0 });
    vi.mocked(getTodayDigest).mockResolvedValue(sampleDigest());
    vi.mocked(dismissTodayDigest).mockResolvedValue({
      ...sampleDigest(),
      dismissed: true,
      dismissedAt: "2026-12-15T09:10:00Z",
    });

    render(<DigestBell workspaceId="ws-1" />);
    const bell = screen.getByRole("button", { name: /Open daily revision digest/i });
    expect(screen.getByTestId("digest-unread-dot")).toBeInTheDocument();
    await user.click(bell);

    expect(
      await screen.findByRole("dialog", { name: "Daily revision digest" }),
    ).toBeVisible();
    expect(await screen.findByText("Async/Await")).toBeVisible();
    expect(screen.getByText("Event Loop")).toBeVisible();
    expect(screen.getByText("Microtasks")).toBeVisible();
    expect(screen.getByText("What is a Promise?")).toBeVisible();
    expect(screen.getByText("Connect Async/Await and Event Loop")).toBeVisible();

    const correct = screen.getByRole("button", {
      name: "A future value from asynchronous work.",
    });
    await user.click(correct);
    expect(screen.getByText("Correct")).toBeVisible();
    const conceptLinks = screen.getAllByRole("link", { name: "Review concept" });
    expect(conceptLinks[0].getAttribute("href")).toBe("/w/ws-1/chat/chat-1?node=node-a");

    await user.click(screen.getByRole("button", { name: "Dismiss for today" }));
    await waitFor(() => expect(dismissTodayDigest).toHaveBeenCalledWith("ws-1"));
    expect((await screen.findAllByText("Dismissed for today")).length).toBeGreaterThan(0);
    expect(screen.queryByRole("button", { name: "Dismiss for today" })).not.toBeInTheDocument();

    await user.click(screen.getByRole("button", { name: "Close drawer" }));
    await waitFor(() =>
      expect(screen.queryByTestId("digest-unread-dot")).not.toBeInTheDocument(),
    );
    expect(
      screen.getByRole("button", { name: "Open daily revision digest" }),
    ).toBeInTheDocument();
  });

  it("shows a retryable error when the digest request fails and supports reveal quizzes", async () => {
    const user = userEvent.setup({ pointerEventsCheck: 0 });
    vi.mocked(getTodayDigest)
      .mockRejectedValueOnce(new Error("Digest unavailable"))
      .mockResolvedValueOnce(sampleDigest());
    render(<DigestBell workspaceId="ws-1" />);
    await user.click(screen.getByRole("button", { name: /Open daily revision digest/i }));
    expect(await screen.findByText("Could not load today's digest")).toBeVisible();
    await user.click(screen.getByRole("button", { name: "Retry" }));
    expect(await screen.findByText("What is a Promise?")).toBeVisible();

    const revealDigest = sampleDigest();
    revealDigest.payload.quiz = {
      sourceKind: "concept",
      question: "What do you remember about “Event Loop”?",
      answer: "Schedules and drains queued tasks.",
      mode: "reveal",
      options: [],
      targetRef: { workspaceId: "ws-1", conceptId: "c2" },
    };
    render(
      <DigestDrawer
        workspaceId="ws-1"
        isOpen
        onClose={vi.fn()}
        digest={revealDigest}
        loading={false}
        error={null}
        dismissing={false}
        onRetry={vi.fn()}
        onDismiss={vi.fn()}
      />,
    );
    await user.click(screen.getByRole("button", { name: "Reveal answer" }));
    expect(screen.getAllByText("Schedules and drains queued tasks.").length).toBeGreaterThan(0);
  });
});
