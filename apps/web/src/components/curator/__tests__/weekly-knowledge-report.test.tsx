import { render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { beforeEach, describe, expect, it, vi } from "vitest";
import type {
  WeeklyKnowledgeReport,
  WeeklyReportActionResponse,
  WeeklyReportItem,
} from "@graphmind/shared";
import { WeeklyKnowledgeReportCard } from "../WeeklyKnowledgeReportCard";
import * as weeklyReportApi from "@/lib/weeklyReportApi";
import { buildChatUrl, buildNodeUrl } from "@/lib/urls";
import { expectNoA11yViolations } from "@/test/a11y";

const mockPush = vi.hoisted(() => vi.fn());

vi.mock("next/navigation", () => ({
  useRouter: () => ({ push: mockPush }),
}));

vi.mock("@/lib/weeklyReportApi", () => ({
  getWeeklyReport: vi.fn(),
  dismissWeeklyReport: vi.fn(),
  applyWeeklyReportItemAction: vi.fn(),
}));

function makeGapItem(overrides: Partial<WeeklyReportItem> = {}): WeeklyReportItem {
  return {
    id: "wkri_gap",
    reportId: "wkr_1",
    type: "knowledge_gap",
    status: "open",
    position: 0,
    rationale: "Event Loops is a prerequisite for Asyncio High-Level APIs.",
    payload: {
      gapId: "python:event_loop",
      conceptName: "Event Loops & Task Schedulers",
      domain: "Python Concurrency",
      severity: "high",
      status: "missing",
      suggestedAction: "Explore fundamentals of Event Loops & Task Schedulers.",
    },
    actedAt: null,
    actionResult: null,
    ...overrides,
  };
}

function makeConnectionItem(
  overrides: Partial<WeeklyReportItem> = {}
): WeeklyReportItem {
  return {
    id: "wkri_conn",
    reportId: "wkr_1",
    type: "connection_suggestion",
    status: "open",
    position: 1,
    rationale: "Shares concept Coroutines & Tasks with 'Connected note'.",
    payload: {
      sourceNodeId: "node_src",
      sourceChatId: "chat_src",
      sourceTitle: "Isolated note",
      sourcePreview: "Isolated preview",
      targetNodeId: "node_tgt",
      targetChatId: "chat_tgt",
      targetTitle: "Connected note",
      targetPreview: "Connected preview",
      sharedConceptIds: ["concept_1"],
      sharedConcepts: ["Coroutines & Tasks"],
      sharedDomains: ["Python Concurrency"],
      suggestedRelation: "connection",
    },
    actedAt: null,
    actionResult: null,
    ...overrides,
  };
}

function makeShallowItem(
  overrides: Partial<WeeklyReportItem> = {}
): WeeklyReportItem {
  return {
    id: "wkri_shallow",
    reportId: "wkr_1",
    type: "shallow_exploration",
    status: "open",
    position: 2,
    rationale: "Marked explored but not yet quizzed; test it to find remaining gaps.",
    payload: {
      conceptId: "concept_shallow",
      conceptName: "Generators & Iterators",
      domain: "Python Concurrency",
      masteryLevel: "explored",
      confidenceScore: 0.3,
      timesQuizzed: 0,
      reason: "never_quizzed",
      suggestedPrompt: "Go deeper on Generators & Iterators.",
    },
    actedAt: null,
    actionResult: null,
    ...overrides,
  };
}

function makeReport(
  overrides: Partial<WeeklyKnowledgeReport> = {}
): WeeklyKnowledgeReport {
  return {
    id: "wkr_1",
    workspaceId: "ws_1",
    weekStart: "2026-12-14T00:00:00Z",
    weekEnd: "2026-12-20T00:00:00Z",
    generatedAt: "2026-12-16T10:00:00Z",
    dismissedAt: null,
    dismissed: false,
    insight: {
      conceptA: {
        id: "concept_a",
        name: "Coroutines & Tasks",
        domain: "Python Concurrency",
      },
      conceptB: {
        id: "concept_b",
        name: "Event Loops & Task Schedulers",
        domain: "Python Concurrency",
      },
      relation: "prerequisite",
      rationale:
        "You have explored Coroutines & Tasks and Event Loops; one supports the other.",
    },
    items: [makeGapItem(), makeConnectionItem(), makeShallowItem()],
    ...overrides,
  };
}

function renderCard(
  props: Partial<React.ComponentProps<typeof WeeklyKnowledgeReportCard>> = {}
) {
  return render(<WeeklyKnowledgeReportCard workspaceId="ws_1" {...props} />);
}

describe("WeeklyKnowledgeReportCard", () => {
  beforeEach(() => {
    vi.resetAllMocks();
    mockPush.mockClear();
    vi.mocked(weeklyReportApi.getWeeklyReport).mockResolvedValue(makeReport());
  });

  it("renders persisted insight and grouped sections with accessible semantics", async () => {
    renderCard();

    expect(await screen.findByTestId("weekly-knowledge-report")).toBeVisible();
    expect(screen.getByText("Weekly knowledge report")).toBeVisible();
    expect(screen.getByText("Dec 14 – Dec 20, 2026")).toBeVisible();
    expect(screen.getByText("Prerequisite connection")).toBeVisible();
    expect(screen.getAllByText("Coroutines & Tasks").length).toBeGreaterThan(0);
    expect(screen.getByText(/You have explored Coroutines/)).toBeVisible();
    expect(
      screen.getByRole("heading", { name: "Connection suggestions" })
    ).toBeVisible();
    expect(
      screen.getByRole("heading", { name: "Shallow explorations" })
    ).toBeVisible();
    expect(
      screen.getByRole("heading", { name: "Knowledge gaps" })
    ).toBeVisible();
    expect(
      screen.getAllByText("Event Loops & Task Schedulers").length
    ).toBeGreaterThan(0);
    expect(screen.getByText("Never quizzed")).toBeVisible();
    expect(screen.getByText("Isolated note")).toBeVisible();
    expect(screen.getByText("Connected note")).toBeVisible();
    await expectNoA11yViolations(document.body);
  });

  it("opens nodes with canonical URL helpers", async () => {
    const user = userEvent.setup();
    renderCard();

    await screen.findByTestId("weekly-knowledge-report");
    await user.click(
      screen.getByRole("button", { name: "Open node: Isolated note" })
    );
    expect(mockPush).toHaveBeenLastCalledWith(
      buildNodeUrl("ws_1", "chat_src", "node_src")
    );
    await user.click(
      screen.getByRole("button", {
        name: "Open suggested match: Connected note",
      })
    );
    expect(mockPush).toHaveBeenLastCalledWith(
      buildNodeUrl("ws_1", "chat_tgt", "node_tgt")
    );
  });

  it("runs adopt-gap, create-link, and explore actions with persisted item updates", async () => {
    const user = userEvent.setup();
    const masteryListener = vi.fn();
    window.addEventListener("concept-mastery-updated", masteryListener);

    vi.mocked(weeklyReportApi.applyWeeklyReportItemAction)
      .mockResolvedValueOnce({
        item: makeGapItem({
          status: "adopted",
          actedAt: "2026-12-16T11:00:00Z",
          actionResult: {
            type: "concept",
            conceptId: "concept_adopted",
            conceptName: "Event Loops & Task Schedulers",
          },
        }),
        result: {
          type: "concept",
          conceptId: "concept_adopted",
          conceptName: "Event Loops & Task Schedulers",
        },
      } satisfies WeeklyReportActionResponse)
      .mockResolvedValueOnce({
        item: makeConnectionItem({
          status: "linked",
          actedAt: "2026-12-16T11:01:00Z",
          actionResult: {
            type: "edge",
            edgeId: "edge_conn_1",
            sourceNodeId: "node_src",
            targetNodeId: "node_tgt",
          },
        }),
        result: {
          type: "edge",
          edgeId: "edge_conn_1",
          sourceNodeId: "node_src",
          targetNodeId: "node_tgt",
        },
      } satisfies WeeklyReportActionResponse)
      .mockResolvedValueOnce({
        item: makeShallowItem({
          status: "explored",
          actedAt: "2026-12-16T11:02:00Z",
          actionResult: {
            type: "node",
            nodeId: "node_new",
            chatId: "node_new",
            created: true,
          },
        }),
        result: {
          type: "node",
          nodeId: "node_new",
          chatId: "node_new",
          created: true,
        },
      } satisfies WeeklyReportActionResponse);

    renderCard();
    await screen.findByTestId("weekly-knowledge-report");

    await user.click(screen.getByRole("button", { name: "Adopt gap" }));
    await waitFor(() => {
      expect(weeklyReportApi.applyWeeklyReportItemAction).toHaveBeenCalledWith(
        "ws_1",
        "wkr_1",
        "wkri_gap",
        "adopt_gap"
      );
    });
    expect(await screen.findByText("Adopted")).toBeVisible();
    expect(
      screen.queryByRole("button", { name: "Adopt gap" })
    ).not.toBeInTheDocument();
    expect(masteryListener).toHaveBeenCalledTimes(1);
    expect(screen.getByText(/Adopted “Event Loops/)).toBeVisible();

    await user.click(screen.getByRole("button", { name: "Create link" }));
    await waitFor(() => {
      expect(weeklyReportApi.applyWeeklyReportItemAction).toHaveBeenCalledWith(
        "ws_1",
        "wkr_1",
        "wkri_conn",
        "create_link"
      );
    });
    expect(await screen.findByText("Linked")).toBeVisible();
    expect(
      screen.queryByRole("button", { name: "Create link" })
    ).not.toBeInTheDocument();
    expect(screen.getByText("Connection link created.")).toBeVisible();
    expect(masteryListener).toHaveBeenCalledTimes(1);

    await user.click(screen.getByRole("button", { name: "Explore" }));
    await waitFor(() => {
      expect(weeklyReportApi.applyWeeklyReportItemAction).toHaveBeenCalledWith(
        "ws_1",
        "wkr_1",
        "wkri_shallow",
        "explore"
      );
    });
    expect(await screen.findByText("Explored")).toBeVisible();
    expect(screen.getByText("Exploration prompt saved.")).toBeVisible();
    expect(masteryListener).toHaveBeenCalledTimes(2);
    expect(mockPush).toHaveBeenLastCalledWith(
      buildChatUrl("ws_1", "node_new")
    );
    expect(
      screen.getByRole("button", {
        name: "Open explored node: Generators & Iterators",
      })
    ).toBeVisible();
    window.removeEventListener("concept-mastery-updated", masteryListener);
  });

  it("retries failed item actions and failed report loads", async () => {
    const user = userEvent.setup();
    vi.mocked(weeklyReportApi.getWeeklyReport)
      .mockRejectedValueOnce(new Error("Report unavailable"))
      .mockResolvedValueOnce(makeReport());
    vi.mocked(weeklyReportApi.applyWeeklyReportItemAction)
      .mockRejectedValueOnce(new Error("Action unavailable"))
      .mockResolvedValueOnce({
        item: makeShallowItem({
          status: "explored",
          actedAt: "2026-12-16T11:02:00Z",
          actionResult: {
            type: "node",
            nodeId: "node_new",
            chatId: "node_new",
            created: true,
          },
        }),
        result: {
          type: "node",
          nodeId: "node_new",
          chatId: "node_new",
          created: true,
        },
      } satisfies WeeklyReportActionResponse);

    renderCard();

    expect(await screen.findByText("Report unavailable")).toBeVisible();
    await user.click(screen.getByRole("button", { name: "Retry" }));
    await screen.findByTestId("weekly-knowledge-report");

    await user.click(screen.getByRole("button", { name: "Explore" }));
    expect(await screen.findByText("Action unavailable")).toBeVisible();
    await expectNoA11yViolations(document.body);

    await user.click(screen.getByRole("button", { name: "Retry" }));
    await waitFor(() => {
      expect(weeklyReportApi.applyWeeklyReportItemAction).toHaveBeenCalledTimes(2);
    });
    expect(await screen.findByText("Explored")).toBeVisible();
  });

  it("dismisses after persistence, handles dismiss errors with retry, and hides dismissed reports", async () => {
    const user = userEvent.setup();
    const onDismissed = vi.fn();
    vi.mocked(weeklyReportApi.dismissWeeklyReport)
      .mockRejectedValueOnce(new Error("Dismiss unavailable"))
      .mockResolvedValueOnce(
        makeReport({
          dismissed: true,
          dismissedAt: "2026-12-16T12:00:00Z",
        })
      );

    const { unmount } = renderCard({ onDismissed });
    await screen.findByTestId("weekly-knowledge-report");
    await user.click(
      screen.getByRole("button", { name: "Dismiss weekly report" })
    );
    expect(await screen.findByText("Dismiss unavailable")).toBeVisible();
    await user.click(screen.getByRole("button", { name: "Retry" }));
    await waitFor(() => {
      expect(onDismissed).toHaveBeenCalled();
    });
    expect(
      screen.queryByTestId("weekly-knowledge-report")
    ).not.toBeInTheDocument();
    unmount();

    const dismissedReport = makeReport({
      dismissed: true,
      dismissedAt: "2026-12-16T12:00:00Z",
    });
    vi.mocked(weeklyReportApi.getWeeklyReport).mockResolvedValueOnce(
      dismissedReport
    );
    const hidden = renderCard({ onDismissed });
    await waitFor(() => {
      expect(onDismissed).toHaveBeenCalledTimes(2);
    });
    expect(
      screen.queryByTestId("weekly-knowledge-report")
    ).not.toBeInTheDocument();
    hidden.unmount();

    const reopenDismissed = vi.fn();
    vi.mocked(weeklyReportApi.getWeeklyReport).mockResolvedValueOnce(
      dismissedReport
    );
    renderCard({ showDismissed: true, onDismissed: reopenDismissed });
    expect(await screen.findByText("Dismissed")).toBeVisible();
    await user.click(screen.getByRole("button", { name: "Hide report" }));
    expect(reopenDismissed).toHaveBeenCalled();
  });

  it("renders an honest empty report and locked/resolved states", async () => {
    vi.mocked(weeklyReportApi.getWeeklyReport).mockResolvedValueOnce(
      makeReport({ items: [], insight: null })
    );
    const { unmount } = renderCard();
    expect(await screen.findByTestId("weekly-knowledge-report")).toBeVisible();
    expect(
      screen.getByText(/Explore at least two concepts/)
    ).toBeVisible();
    expect(
      screen.getByText(/Not enough workspace activity for suggestions/)
    ).toBeVisible();
    expect(
      screen.getByText(/No isolated nodes need a connection suggestion/)
    ).toBeVisible();
    expect(
      screen.getByText(/No shallow explorations flagged this week/)
    ).toBeVisible();
    expect(
      screen.getByText(/No prerequisite gaps detected this week/)
    ).toBeVisible();
    await expectNoA11yViolations(document.body);
    unmount();
  });
});
