import { render, screen, waitFor, fireEvent } from "@testing-library/react";
import { beforeEach, expect, it, vi } from "vitest";
import { DailyPlanPanel } from "../DailyPlanPanel";
import { TopicBriefDrawer } from "../TopicBriefDrawer";
import { curriculumFixture, dailyPlanFixture } from "./fixtures";
import { useDailyPlan } from "@/hooks/useDailyPlan";
import {
  readDailyPlan,
  catchUpDailyPlan,
  readTopicBrief,
  openTopicSession,
  listTopicSessions,
  setTopicProgress,
} from "@/lib/roadmapApi";

vi.mock("next/navigation", () => ({
  useRouter: () => ({ push: vi.fn() }),
  usePathname: () => "/w/ws",
}));
vi.mock("@/lib/roadmapApi", () => ({
  readDailyPlan: vi.fn(),
  catchUpDailyPlan: vi.fn(),
  readTopicBrief: vi.fn(),
  openTopicSession: vi.fn(),
  listTopicSessions: vi.fn(),
  setTopicProgress: vi.fn(),
}));

const deadlineProfile = {
  ...curriculumFixture().profile,
  startDate: "2026-12-15",
  targetDate: "2026-12-20",
  dailyMinutes: 60,
};

beforeEach(() => {
  vi.clearAllMocks();
  vi.mocked(listTopicSessions).mockResolvedValue({ sessions: [] });
});

it("shows today's unlocked lessons, progress, catch-up and collapsible full schedule", () => {
  const retry = vi.fn();
  const catchUp = vi.fn();
  const open = vi.fn();
  render(
    <DailyPlanPanel
      workspaceId="ws"
      profile={deadlineProfile}
      plan={dailyPlanFixture()}
      loading={false}
      error={null}
      catchUpError={null}
      catchingUp={false}
      canWrite
      progress={{
        chosen: { topicId: "chosen", status: "in_progress", completedAt: null },
      }}
      onOpenTopic={open}
      onRetry={retry}
      onCatchUp={catchUp}
    />,
  );
  expect(screen.getByRole("heading", { name: "Daily plan" })).toBeVisible();
  expect(screen.getByText("Day 1 of 2")).toBeVisible();
  expect(screen.getByText("In progress")).toBeVisible();
  expect(screen.getByText(/Day 1 · 2026-12-15 · 60 min/)).toBeVisible();
  fireEvent.click(screen.getByRole("button", { name: "Open chosen" }));
  expect(open).toHaveBeenCalledWith("chosen");
  fireEvent.click(screen.getByRole("button", { name: "Catch up one day" }));
  expect(catchUp).toHaveBeenCalledTimes(1);
  expect(screen.queryByText(/Day 2 · 2026-12-16/)).not.toBeInTheDocument();
  fireEvent.click(screen.getByRole("button", { name: "Full schedule" }));
  expect(screen.getByText(/Day 2 · 2026-12-16/)).toBeVisible();
  expect(screen.getByText("Locked")).toBeVisible();
  expect(screen.getByText("Unlocks 2026-12-16")).toBeVisible();
  expect(
    screen.queryByRole("button", { name: "Open topic2" }),
  ).not.toBeInTheDocument();
});

it("shows loading, read error with retry, and catch-up errors", () => {
  const retry = vi.fn();
  const { rerender } = render(
    <DailyPlanPanel
      workspaceId="ws"
      profile={deadlineProfile}
      plan={null}
      loading
      error={null}
      catchUpError={null}
      catchingUp={false}
      canWrite
      onRetry={retry}
      onCatchUp={vi.fn()}
    />,
  );
  expect(screen.getByRole("status")).toHaveTextContent("Loading daily plan");
  rerender(
    <DailyPlanPanel
      workspaceId="ws"
      profile={deadlineProfile}
      plan={null}
      loading={false}
      error="Could not load plan"
      catchUpError={null}
      catchingUp={false}
      canWrite
      onRetry={retry}
      onCatchUp={vi.fn()}
    />,
  );
  fireEvent.click(screen.getByRole("button", { name: "Retry" }));
  expect(retry).toHaveBeenCalledTimes(1);
  rerender(
    <DailyPlanPanel
      workspaceId="ws"
      profile={deadlineProfile}
      plan={dailyPlanFixture()}
      loading={false}
      error={null}
      catchUpError="Could not catch up one day. Try again."
      catchingUp={false}
      canWrite
      onRetry={retry}
      onCatchUp={vi.fn()}
    />,
  );
  expect(screen.getByRole("alert")).toHaveTextContent(
    "Could not catch up one day.",
  );
});

it("disables catch-up when all days are unlocked and for read-only viewers", () => {
  const { rerender } = render(
    <DailyPlanPanel
      workspaceId="ws"
      profile={deadlineProfile}
      plan={dailyPlanFixture({
        effectiveDay: 2,
        fullyUnlocked: true,
        canCatchUp: false,
      })}
      loading={false}
      error={null}
      catchUpError={null}
      catchingUp={false}
      canWrite
      onRetry={vi.fn()}
      onCatchUp={vi.fn()}
    />,
  );
  expect(
    screen.getByRole("button", { name: "All days unlocked" }),
  ).toBeDisabled();
  rerender(
    <DailyPlanPanel
      workspaceId="ws"
      profile={deadlineProfile}
      plan={dailyPlanFixture()}
      loading={false}
      error={null}
      catchUpError={null}
      catchingUp={false}
      canWrite={false}
      onRetry={vi.fn()}
      onCatchUp={vi.fn()}
    />,
  );
  expect(
    screen.getByRole("button", { name: "Catch up one day" }),
  ).toBeDisabled();
});

function PlanHarness({ revisionId = "revision" }: { revisionId?: string }) {
  const state = useDailyPlan("ws", deadlineProfile, revisionId);
  return (
    <div>
      <span data-testid="state">
        {state.loading
          ? "loading"
          : state.error
            ? `error:${state.error}`
            : state.plan
              ? `plan:${state.plan.effectiveDay}`
              : "empty"}
      </span>
      <span data-testid="catchup-error">{state.catchUpError ?? ""}</span>
      <button onClick={state.retry}>Retry hook</button>
      <button onClick={() => void state.catchUp()}>Catch up hook</button>
    </div>
  );
}

it("loads and retries the daily plan from the hook", async () => {
  let resolveRead!: (value: ReturnType<typeof dailyPlanFixture>) => void;
  vi.mocked(readDailyPlan).mockImplementationOnce(
    () =>
      new Promise((resolve) => {
        resolveRead = resolve;
      }),
  );
  render(<PlanHarness />);
  expect(screen.getByTestId("state")).toHaveTextContent("loading");
  resolveRead(dailyPlanFixture());
  await waitFor(() =>
    expect(screen.getByTestId("state")).toHaveTextContent("plan:1"),
  );

  vi.mocked(readDailyPlan)
    .mockRejectedValueOnce(new Error("Plan offline"))
    .mockResolvedValueOnce(dailyPlanFixture({ effectiveDay: 2 }));
  render(<PlanHarness revisionId="revision-2" />);
  const states = await screen.findAllByTestId("state");
  await waitFor(() =>
    expect(states[states.length - 1]).toHaveTextContent("error:Plan offline"),
  );
  const retryButtons = screen.getAllByRole("button", { name: "Retry hook" });
  fireEvent.click(retryButtons[retryButtons.length - 1]);
  await waitFor(() =>
    expect(states[states.length - 1]).toHaveTextContent("plan:2"),
  );
});

it("handles catch-up success and keeps the plan on catch-up failure", async () => {
  vi.mocked(readDailyPlan).mockResolvedValue(dailyPlanFixture());
  render(<PlanHarness />);
  await waitFor(() =>
    expect(screen.getByTestId("state")).toHaveTextContent("plan:1"),
  );
  vi.mocked(catchUpDailyPlan).mockRejectedValueOnce(
    new Error("Catch-up unavailable"),
  );
  fireEvent.click(screen.getByRole("button", { name: "Catch up hook" }));
  await waitFor(() =>
    expect(screen.getByTestId("catchup-error")).toHaveTextContent(
      "Catch-up unavailable",
    ),
  );
  expect(screen.getByTestId("state")).toHaveTextContent("plan:1");
  vi.mocked(catchUpDailyPlan).mockResolvedValueOnce(
    dailyPlanFixture({
      effectiveDay: 2,
      catchUpThroughDay: 2,
      fullyUnlocked: true,
      canCatchUp: false,
    }),
  );
  fireEvent.click(screen.getByRole("button", { name: "Catch up hook" }));
  await waitFor(() =>
    expect(screen.getByTestId("state")).toHaveTextContent("plan:2"),
  );
  expect(screen.getByTestId("catchup-error")).toHaveTextContent("");
});

it("disables lesson start and progress for a locked topic with a lock notice", async () => {
  const view = curriculumFixture();
  const item = view.candidate.items.find((entry) => entry.id === "topic2")!;
  vi.mocked(readTopicBrief).mockResolvedValue({
    item,
    resources: [],
    prerequisites: [],
    progress: { topicId: "topic2", status: "not_started", completedAt: null },
    defaultChatId: null,
    latestCheck: null,
  });
  render(
    <TopicBriefDrawer
      view={view}
      topicId="topic2"
      onClose={vi.fn()}
      onProgress={vi.fn()}
      locked
      unlockDate="2026-12-16"
    />,
  );
  await screen.findByRole("heading", { name: "topic2" });
  expect(screen.getByRole("status")).toHaveTextContent(
    "This topic is locked until 2026-12-16",
  );
  expect(screen.getByRole("button", { name: "Start learning" })).toBeDisabled();
  expect(screen.getByRole("button", { name: "Mark completed" })).toBeDisabled();
  fireEvent.click(screen.getByRole("button", { name: "Learning details" }));
  const fresh = await screen.findByRole("button", {
    name: "Start a new lesson conversation",
  });
  expect(fresh).toBeDisabled();
  fireEvent.click(fresh);
  expect(openTopicSession).not.toHaveBeenCalled();
  expect(setTopicProgress).not.toHaveBeenCalled();
});
