import { render, screen, fireEvent, waitFor } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { CanvasCard } from "@/components/canvas/CanvasCard";
import type { CanvasItem } from "@/lib/canvas/types";
import type {
  CurriculumItemData,
  PrerequisiteRef,
  TopicBrief,
  TopicGateState,
  TopicSelfAssessmentData,
} from "@/lib/roadmapTypes";
import { curriculumFixture } from "./fixtures";
import { PrerequisiteGuidance } from "../PrerequisiteGuidance";
import { TopicBriefDrawer } from "../TopicBriefDrawer";
import { TopicRow } from "../TopicRow";
import {
  readTopicBrief,
  listTopicSessions,
  openTopicSession,
  setTopicSelfAssessment,
} from "@/lib/roadmapApi";

const push = vi.hoisted(() => vi.fn());
vi.mock("next/navigation", () => ({
  useRouter: () => ({ push }),
  usePathname: () => "/w/ws",
}));
vi.mock("@/lib/roadmapApi", () => ({
  readTopicBrief: vi.fn(),
  openTopicSession: vi.fn(),
  listTopicSessions: vi.fn(),
  setTopicProgress: vi.fn(),
  setTopicSelfAssessment: vi.fn(),
}));

const lineControl: PrerequisiteRef = { topicId: "topic1", title: "Line control" };
const simpleFormsGate: TopicGateState = {
  topicId: "topic2",
  locked: true,
  prerequisites: [lineControl],
  missingPrerequisites: [lineControl],
};
const unlockedGate: TopicGateState = {
  topicId: "topic2",
  locked: false,
  prerequisites: [lineControl],
  missingPrerequisites: [],
};

function topic(id: string, title: string): CurriculumItemData {
  return {
    id,
    kind: "topic",
    order: 0,
    path: "core",
    title,
    brief: `Learn ${title}`,
    objectives: [`Explain ${title}`],
    exercise: "Practice",
    format: "concepts",
    estimateMinutes: 60,
    participation: "active",
  };
}

function briefFor(
  view: ReturnType<typeof curriculumFixture>,
  topicId: string,
  overrides: Partial<TopicBrief> = {},
): TopicBrief {
  const item = view.candidate.items.find((candidate) => candidate.id === topicId)!;
  return {
    item,
    resources: [],
    prerequisites: [],
    progress: { topicId, status: "not_started", completedAt: null },
    defaultChatId: null,
    latestCheck: null,
    gate: unlockedGate,
    missingPrerequisites: [],
    ...overrides,
  };
}

function lockedView() {
  const view = curriculumFixture();
  view.gates = {
    topic1: {
      topicId: "topic1",
      locked: false,
      prerequisites: [],
      missingPrerequisites: [],
    },
    chosen: {
      topicId: "chosen",
      locked: false,
      prerequisites: [],
      missingPrerequisites: [],
    },
    topic2: simpleFormsGate,
  };
  return view;
}

beforeEach(() => {
  vi.clearAllMocks();
  const view = curriculumFixture();
  vi.mocked(readTopicBrief).mockResolvedValue(briefFor(view, "chosen"));
  vi.mocked(listTopicSessions).mockResolvedValue({ sessions: [] });
});

describe("prerequisite gate UI", () => {
  it("shows an accessible lock indicator, dims locked rows, and keeps guidance openable", () => {
    const open = vi.fn();
    const { container } = render(
      <TopicRow
        topic={topic("topic2", "Simple forms")}
        progress={{ topicId: "topic2", status: "not_started", completedAt: null }}
        gate={simpleFormsGate}
        onOpen={open}
      />,
    );
    const row = screen.getByRole("button", {
      name: "Open Simple forms, locked until Line control completed",
    });
    expect(row).toHaveClass("opacity-60", "motion-reduce:transition-none");
    expect(screen.getByText("Locked · Line control")).toBeVisible();
    expect(row.querySelector("svg")).not.toBeNull();
    expect(row.className).not.toMatch(/zinc|bg-white|#fff/i);
    expect(container.textContent).toContain("Locked");
    fireEvent.click(row);
    expect(open).toHaveBeenCalledWith("topic2");

    const unlocked = render(
      <TopicRow
        topic={topic("topic2", "Simple forms")}
        progress={{ topicId: "topic2", status: "not_started", completedAt: null }}
        gate={unlockedGate}
        onOpen={vi.fn()}
      />,
    );
    const unlockedRow = unlocked.getByRole("button", { name: "Open Simple forms" });
    expect(unlockedRow.className).not.toContain("opacity-60");
    expect(unlockedRow.className).toContain("transition-[opacity,background-color]");
    expect(unlockedRow.className).toContain("motion-reduce:transition-none");
    expect(unlocked.container.textContent).not.toContain("Locked");
  });

  it("renders locked canvas nodes with accessible text and dimmed styling", () => {
    const item: CanvasItem = {
      id: "topic2",
      kind: "topic",
      title: "Simple forms",
      summary: "Build forms from observation",
      metaLabel: "Core",
      itemIds: ["topic2"],
      selectionId: "topic2",
      lane: "side",
      parentId: "phase",
      originId: "phase",
      order: 1,
    };
    render(
      <CanvasCard
        item={item}
        compact
        selected={false}
        streaming={false}
        onSelect={vi.fn()}
        locked
        lockedLabel="Locked. Complete Line control first."
      />,
    );
    const card = screen.getByRole("button", {
      name: "Simple forms — Locked. Complete Line control first.",
    });
    expect(card).toHaveAttribute("data-locked", "true");
    expect(card).toHaveClass("opacity-60", "motion-reduce:transition-none");
    expect(card).toHaveTextContent("Locked · Core");
  });

  it("renders shared guidance with named prerequisites and a working action using semantic tokens", () => {
    const onOpen = vi.fn();
    render(
      <PrerequisiteGuidance
        message="To fully understand Simple forms, explore Line control first."
        prerequisites={[lineControl]}
        onOpen={onOpen}
      />,
    );
    const note = screen.getByRole("note", { name: "Prerequisite guidance" });
    expect(note).toHaveTextContent("Line control");
    expect(note).toHaveClass("bg-background-secondary", "border-border-subtle");
    expect(note.className).not.toMatch(/zinc|bg-white|#fff/i);
    expect(note).toHaveTextContent("guidance only");
    fireEvent.click(
      screen.getByRole("button", { name: "Explore prerequisite Line control" }),
    );
    expect(onOpen).toHaveBeenCalledWith("topic1");
  });

  it("opens the missing prerequisite topic brief from guidance", async () => {
    const view = lockedView();
    vi.mocked(readTopicBrief).mockImplementation(async (_workspaceId, topicId) => {
      if (topicId === "topic2") {
        return briefFor(view, "topic2", {
          item: topic("topic2", "Simple forms"),
          gate: simpleFormsGate,
          missingPrerequisites: [lineControl],
        });
      }
      return briefFor(view, "topic1", {
        item: topic("topic1", "Line control"),
      });
    });
    const onOpenTopic = vi.fn();
    render(
      <TopicBriefDrawer
        view={view}
        topicId="topic2"
        onClose={vi.fn()}
        onProgress={vi.fn()}
        onOpenTopic={onOpenTopic}
      />,
    );
    expect(await screen.findByRole("heading", { name: "Simple forms" })).toBeVisible();
    expect(
      screen.getByRole("note", { name: "Prerequisite guidance" }),
    ).toHaveTextContent("Line control");
    fireEvent.click(
      screen.getByRole("button", { name: "Explore prerequisite Line control" }),
    );
    await waitFor(() =>
      expect(readTopicBrief).toHaveBeenLastCalledWith(
        "ws",
        "topic1",
        expect.anything(),
      ),
    );
    expect(onOpenTopic).toHaveBeenCalledWith("topic1");
    expect(await screen.findByRole("heading", { name: "Line control" })).toBeVisible();
  });

  it("persists self-assessment, shows pending state, and refreshes gates and dependents", async () => {
    const view = lockedView();
    const unlockedBrief = briefFor(view, "topic2", {
      item: topic("topic2", "Simple forms"),
      gate: unlockedGate,
      missingPrerequisites: [],
      selfAssessment: {
        topicId: "topic2",
        status: "ready",
        updatedAt: "2026-12-15T00:00:00Z",
      },
    });
    vi.mocked(readTopicBrief)
      .mockResolvedValueOnce(
        briefFor(view, "topic2", {
          item: topic("topic2", "Simple forms"),
          gate: simpleFormsGate,
          missingPrerequisites: [lineControl],
        }),
      )
      .mockResolvedValue(unlockedBrief);
    let resolveAssessment!: (value: TopicSelfAssessmentData) => void;
    vi.mocked(setTopicSelfAssessment).mockImplementation(
      () =>
        new Promise((resolve) => {
          resolveAssessment = resolve;
        }),
    );
    const onReload = vi.fn(async () => {});
    render(
      <TopicBriefDrawer
        view={view}
        topicId="topic2"
        onClose={vi.fn()}
        onProgress={vi.fn()}
        onReload={onReload}
      />,
    );
    expect(
      await screen.findByRole("note", { name: "Prerequisite guidance" }),
    ).toBeVisible();
    fireEvent.click(
      screen.getByRole("button", { name: "I already know this" }),
    );
    await waitFor(() =>
      expect(setTopicSelfAssessment).toHaveBeenCalledWith("ws", "topic2", "ready"),
    );
    expect(screen.getByRole("button", { name: "Saving…" })).toBeDisabled();
    resolveAssessment({
      topicId: "topic2",
      status: "ready",
      updatedAt: "2026-12-15T00:00:00Z",
    });
    await waitFor(() => expect(onReload).toHaveBeenCalled());
    await waitFor(() =>
      expect(
        screen.queryByRole("note", { name: "Prerequisite guidance" }),
      ).not.toBeInTheDocument(),
    );
    expect(readTopicBrief).toHaveBeenCalledTimes(2);
    expect(screen.getByText("Saved: I already know this")).toBeVisible();
    expect(
      screen.getByRole("button", { name: "I already know this" }),
    ).toHaveAttribute("aria-pressed", "true");
  });

  it("shows self-assessment errors clearly and supports needs-practice", async () => {
    const view = lockedView();
    vi.mocked(readTopicBrief).mockResolvedValue(
      briefFor(view, "topic2", {
        item: topic("topic2", "Simple forms"),
        gate: simpleFormsGate,
        missingPrerequisites: [lineControl],
      }),
    );
    vi.mocked(setTopicSelfAssessment)
      .mockRejectedValueOnce(new Error("Could not save self-assessment"))
      .mockResolvedValueOnce({
        topicId: "topic2",
        status: "needs_practice",
        updatedAt: "2026-12-15T00:00:00Z",
      });
    render(
      <TopicBriefDrawer
        view={view}
        topicId="topic2"
        onClose={vi.fn()}
        onProgress={vi.fn()}
        onReload={vi.fn(async () => {})}
      />,
    );
    await screen.findByRole("heading", { name: "Simple forms" });
    fireEvent.click(screen.getByRole("button", { name: "Not yet" }));
    expect(await screen.findByRole("alert")).toHaveTextContent(
      "Could not save self-assessment",
    );
    expect(screen.getByRole("button", { name: "Not yet" })).toBeEnabled();
    fireEvent.click(screen.getByRole("button", { name: "Not yet" }));
    await waitFor(() =>
      expect(setTopicSelfAssessment).toHaveBeenLastCalledWith(
        "ws",
        "topic2",
        "needs_practice",
      ),
    );
  });
});
