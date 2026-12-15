import React from "react";
import { render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it, vi, afterEach } from "vitest";
import { expectNoA11yViolations } from "@/test/a11y";
import { PublicCourseView } from "../PublicCourseView";
import { StudioGoalForm } from "../StudioGoalForm";
import { SidePeekBranchSheet } from "@/components/chat/SidePeekBranchSheet";
import { SettingsPage } from "@/components/settings/SettingsPage";
import { FileLibraryView } from "@/components/library/FileLibraryView";
import * as workspaceApi from "@/lib/workspaceApi";
import type { PublicRoadmapDetail } from "@/lib/publicSnapshotApi";
import type { LLMConfig } from "@/hooks/useModelConfig";
import type { FileAttachment } from "@graphmind/shared";
import type { ConversationTree } from "@graphmind/shared";
import { DEFAULT_PREFERENCES } from "@/lib/preferencesApi";

vi.mock("@/components/roadmap/RoadmapCanvas", () => ({
  RoadmapCanvas: ({ onOpenTopic }: { onOpenTopic?: (id: string) => void }) => (
    <div data-testid="roadmap-canvas-mock">
      <button type="button" onClick={() => onOpenTopic?.("pub_topic_async")}>
        Canvas topic
      </button>
    </div>
  ),
}));

const ROADMAP: PublicRoadmapDetail = {
  id: "tmpl-python",
  slug: "python-backend",
  title: "Python Backend Engineering",
  summary: "Asynchronous FastAPI services.",
  category: "backend",
  level: "intermediate",
  snapshotVersion: "2026-10-15.1",
  outcomes: ["Build async services"],
  prerequisites: ["Basic Python"],
  phases: [
    {
      id: "pub_phase_1",
      title: "Phase 1: Async",
      order: 1,
      topics: [
        {
          id: "pub_topic_async",
          slug: "async-basics",
          title: "Async basics",
          brief: "Event loops",
          order: 1,
          path: "core",
          estimateMinutes: 30,
          prerequisites: [],
        },
      ],
    },
  ],
  sources: [
    {
      id: "pub_src_1",
      title: "FastAPI docs",
      url: "https://fastapi.tiangolo.com",
      locator: null,
      kind: "article",
    },
  ],
};

const BRANCH_TREE: ConversationTree = {
  id: "tree-1",
  createdAt: "2026-09-10T00:00:00.000Z",
  updatedAt: "2026-09-10T00:00:00.000Z",
  rootNodeId: "root-1",
  activeNodeId: "node-2",
  nodes: {
    "root-1": {
      id: "root-1",
      parentId: null,
      childrenIds: ["node-1"],
      role: "user",
      content: "What is the attention mechanism?",
      createdAt: "2026-09-10T00:00:00.000Z",
    },
    "node-1": {
      id: "node-1",
      parentId: "root-1",
      childrenIds: ["node-2"],
      role: "assistant",
      content: "Attention lets models focus on relevant tokens.",
      createdAt: "2026-09-10T00:01:00.000Z",
    },
    "node-2": {
      id: "node-2",
      parentId: "node-1",
      childrenIds: [],
      role: "user",
      content: "Explain self-attention.",
      highlightedContext: "Attention mechanism",
      createdAt: "2026-09-10T00:02:00.000Z",
    },
  },
};

const LLM_CONFIG: LLMConfig = {
  provider: "gemini",
  model: "gemini-2.5-flash",
  temperature: 0.7,
  maxTokens: 4096,
  systemPrompt: "",
  geminiApiKey: "",
  openaiApiKey: "",
  anthropicApiKey: "",
  deepseekApiKey: "",
  ollamaBaseUrl: "http://localhost:11434",
};

const LIBRARY_FILES: FileAttachment[] = [
  {
    id: "f-1",
    name: "architecture-diagram.png",
    sizeBytes: 204800,
    mimeType: "image/png",
    fileCategory: "image",
    url: "/files/arch.png",
    metadata: { status: "ready" },
  },
  {
    id: "f-2",
    name: "data-analysis.csv",
    sizeBytes: 10240,
    mimeType: "text/csv",
    fileCategory: "tabular",
    url: "/files/data.csv",
    metadata: { status: "processing", row_count: 50 },
  },
];

/**
 * LSI-047 automated accessibility gate — named surface journeys.
 *
 * Exercises accessible names and live actions on the surfaces that the core
 * axe scenes and primitive tests do not cover directly. These are jsdom
 * component checks; real browser layout, overflow, contrast, touch, and screen
 * readers remain in the optional manual checklist in
 * `docs/integration/evidence/LSI-047.md`.
 */
describe("LSI-047 automated accessibility — surface journeys", () => {
  afterEach(() => {
    vi.restoreAllMocks();
  });

  it("public course view exposes named view tabs, topic controls, and sign-in gate", async () => {
    const user = userEvent.setup();
    const onOpenTopic = vi.fn();
    const onRequireSignIn = vi.fn();
    const onModeChange = vi.fn();
    const { container } = render(
      <PublicCourseView
        roadmap={ROADMAP}
        onOpenTopic={onOpenTopic}
        onRequireSignIn={onRequireSignIn}
        onModeChange={onModeChange}
      />,
    );

    const viewSwitcher = screen.getByRole("tablist", {
      name: "Roadmap view switcher",
    });
    expect(
      within(viewSwitcher).getByRole("tab", { name: "List" }),
    ).toBeVisible();
    expect(
      within(viewSwitcher).getByRole("tab", { name: "Canvas" }),
    ).toBeVisible();

    await user.click(
      screen.getByRole("button", { name: /Async basics/ }),
    );
    expect(onOpenTopic).toHaveBeenCalledWith("async-basics");

    await user.click(
      screen.getByRole("button", { name: /sign in to save this roadmap/i }),
    );
    expect(onRequireSignIn).toHaveBeenCalledTimes(1);

    await user.click(
      within(viewSwitcher).getByRole("tab", { name: "Canvas" }),
    );
    expect(onModeChange).toHaveBeenCalledWith("canvas");
    const canvas = screen.getByTestId("roadmap-canvas-mock");
    expect(canvas).toBeVisible();
    expect(screen.queryByTestId("public-course-outline")).toBeNull();

    await user.click(within(canvas).getByRole("button", { name: "Canvas topic" }));
    expect(onOpenTopic).toHaveBeenCalledWith("async-basics");

    await user.click(
      within(viewSwitcher).getByRole("tab", { name: "List" }),
    );
    expect(screen.getByTestId("public-course-outline")).toBeVisible();

    await expectNoA11yViolations(container);
  });

  it("branch pane exposes named tabs, menu actions, composer send, and delete confirmation", async () => {
    const user = userEvent.setup({ pointerEventsCheck: 0 });
    const onClose = vi.fn();
    const onSendMessage = vi.fn();
    const onSendNewSiblingBranch = vi.fn();
    const onDeleteBranch = vi.fn();
    render(
      <SidePeekBranchSheet
        tree={BRANCH_TREE}
        isOpen
        historyStack={[{ nodeId: "node-2", excerpt: "Attention mechanism" }]}
        historyIndex={0}
        onClose={onClose}
        onNavigateBack={vi.fn()}
        onNavigateForward={vi.fn()}
        onPushBranch={vi.fn()}
        onPromoteToPrimary={vi.fn()}
        onSendMessage={onSendMessage}
        onSendNewSiblingBranch={onSendNewSiblingBranch}
        onDeleteBranch={onDeleteBranch}
      />,
    );

    expect(
      screen.getByRole("button", { name: "Side branch tab options" }),
    ).toBeVisible();
    expect(
      screen.getByRole("button", { name: "Close drawer" }),
    ).toBeVisible();

    const composer = screen.getByPlaceholderText(/Reply to "Attention mechanism"/i);
    await user.type(composer, "Compare with transformers");
    await user.click(
      screen.getByRole("button", { name: "Send follow-up in this branch" }),
    );
    expect(onSendMessage).toHaveBeenCalledWith(
      "Compare with transformers",
      "node-2",
    );

    await user.click(
      screen.getByRole("button", { name: "Side branch tab options" }),
    );
    expect(await screen.findByRole("menuitem", { name: "Rename" })).toBeVisible();
    await user.click(screen.getByRole("menuitem", { name: "Delete" }));
    const dialog = await screen.findByRole("alertdialog", { name: "Delete Branch" });
    expect(dialog).toBeVisible();
    await user.click(within(dialog).getByRole("button", { name: "Delete" }));
    expect(onDeleteBranch).toHaveBeenCalledWith("node-2");

    await expectNoA11yViolations(document.body);

    await user.click(
      screen.getByRole("button", {
        name: "Create new sub-branch exploration on this topic",
      }),
    );
    expect(screen.getByText(/Explore/i)).toBeVisible();
    await user.click(screen.getByRole("button", { name: /Deep Dive/ }));
    expect(onSendNewSiblingBranch).toHaveBeenCalledWith(
      expect.stringContaining("Attention mechanism"),
      "node-1",
      "Attention mechanism",
    );

    await user.click(screen.getByRole("button", { name: "Close drawer" }));
    expect(onClose).toHaveBeenCalled();
  });

  it("generator exposes labelled controls, details toggle, validation alert, and review flow", async () => {
    const user = userEvent.setup();
    const onSubmit = vi.fn().mockResolvedValue(undefined);
    const { container } = render(<StudioGoalForm onSubmit={onSubmit} />);

    const goal = screen.getByRole("textbox", { name: "Learning goal" });
    expect(
      screen.getByRole("tablist", { name: "Roadmap creation path" }),
    ).toBeVisible();
    expect(
      screen.getByRole("tab", { name: "Copy a sample roadmap" }),
    ).toBeVisible();

    await user.click(
      screen.getByRole("button", { name: /Background and planning details/i }),
    );
    expect(
      await screen.findByRole("textbox", { name: /Desired outcome/ }),
    ).toBeVisible();
    expect(screen.getByRole("spinbutton", { name: "Hours per week" })).toBeVisible();

    await user.type(goal, "short");
    expect(await screen.findByRole("alert")).toHaveTextContent(
      /at least 10 characters/i,
    );
    expect(
      screen.getByRole("button", { name: "Review details" }),
    ).toBeDisabled();

    await user.clear(goal);
    await user.type(goal, "Learn to build reliable integration tests");
    await expectNoA11yViolations(container);

    await user.click(screen.getByRole("button", { name: "Review details" }));
    const review = screen.getByTestId("studio-goal-form-review");
    expect(review).toHaveTextContent(
      "Learn to build reliable integration tests",
    );
    expect(screen.queryByRole("textbox")).toBeNull();
    await expectNoA11yViolations(container);

    await user.click(screen.getByRole("button", { name: "Generate roadmap" }));
    await waitFor(() => expect(onSubmit).toHaveBeenCalledTimes(1));
  });

  it("settings exposes tabs, reduced-motion switch, persistence, and reset confirmation", async () => {
    const user = userEvent.setup({ pointerEventsCheck: 0 });
    const onSavePreferences = vi.fn().mockResolvedValue(undefined);
    const onResetDefaults = vi.fn();
    const { container } = render(
      <SettingsPage
        config={LLM_CONFIG}
        onSaveConfig={vi.fn()}
        onResetDefaults={onResetDefaults}
        onNavigateBack={vi.fn()}
        preferences={DEFAULT_PREFERENCES}
        onSavePreferences={onSavePreferences}
      />,
    );

    expect(
      screen.getByRole("tab", { name: "Appearance" }),
    ).toBeVisible();
    await user.click(screen.getByRole("tab", { name: "Appearance" }));

    const reducedMotion = screen.getByRole("switch", {
      name: "Reduced motion",
    });
    expect(reducedMotion).toHaveAttribute("aria-checked", "false");
    await user.click(reducedMotion);
    expect(reducedMotion).toHaveAttribute("aria-checked", "true");

    await user.click(screen.getByRole("tab", { name: "General" }));
    expect(
      screen.getByRole("spinbutton", { name: "Weekly study time" }),
    ).toBeVisible();
    expect(
      screen.getByRole("tablist", { name: "Tutor response style" }),
    ).toBeVisible();

    await user.click(screen.getByRole("button", { name: "Save changes" }));
    expect(onSavePreferences).toHaveBeenCalledWith({ reducedMotion: true });

    await user.click(screen.getByRole("button", { name: "Reset to defaults" }));
    const dialog = await screen.findByRole("alertdialog", {
      name: "Reset local settings",
    });
    expect(dialog).toBeVisible();
    await expectNoA11yViolations(document.body);

    await user.click(within(dialog).getByRole("button", { name: "Reset settings" }));
    expect(onResetDefaults).toHaveBeenCalledTimes(1);
    await waitFor(() =>
      expect(
        screen.queryByRole("alertdialog", { name: "Reset local settings" }),
      ).not.toBeInTheDocument(),
    );

    await expectNoA11yViolations(container);
  });

  it("files library exposes named search, category filters, and delete confirmation", async () => {
    const user = userEvent.setup({ pointerEventsCheck: 0 });
    const fetchSpy = vi
      .spyOn(workspaceApi, "fetchWorkspaceFiles")
      .mockResolvedValue(LIBRARY_FILES);
    const deleteSpy = vi
      .spyOn(workspaceApi, "deleteWorkspaceFile")
      .mockResolvedValue(true);
    const { container } = render(<FileLibraryView workspaceId="ws-1" />);

    await waitFor(() =>
      expect(screen.getByText("architecture-diagram.png")).toBeVisible(),
    );

    expect(
      screen.getByRole("searchbox", { name: "Search files" }),
    ).toBeVisible();
    expect(screen.getByLabelText("Upload files")).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Upload" })).toBeVisible();
    expect(screen.getByRole("tab", { name: /All/ })).toBeVisible();
    for (const label of ["Docs", "Tabular", "Code", "Images"]) {
      expect(screen.getByRole("tab", { name: label })).toBeVisible();
    }

    const search = screen.getByRole("searchbox", { name: "Search files" });
    await user.type(search, "data-analysis");
    expect(screen.getByText("data-analysis.csv")).toBeVisible();
    expect(screen.queryByText("architecture-diagram.png")).toBeNull();
    await user.clear(search);

    await user.click(screen.getByRole("tab", { name: "Tabular" }));
    await waitFor(() =>
      expect(fetchSpy).toHaveBeenCalledWith("ws-1", "tabular"),
    );
    await user.click(screen.getByRole("tab", { name: /All/ }));
    await waitFor(() =>
      expect(screen.getByText("architecture-diagram.png")).toBeVisible(),
    );

    const deleteTrigger = screen.getByRole("button", {
      name: "Delete architecture-diagram.png",
    });
    await user.click(deleteTrigger);
    const dialog = await screen.findByRole("alertdialog", {
      name: "Delete file permanently?",
    });
    expect(dialog).toBeVisible();
    await expectNoA11yViolations(document.body);

    await user.keyboard("{Escape}");
    await waitFor(() =>
      expect(
        screen.queryByRole("alertdialog", { name: "Delete file permanently?" }),
      ).not.toBeInTheDocument(),
    );
    expect(deleteTrigger).toHaveFocus();

    await user.click(deleteTrigger);
    await user.click(
      within(
        await screen.findByRole("alertdialog", {
          name: "Delete file permanently?",
        }),
      ).getByRole("button", { name: "Delete File" }),
    );
    await waitFor(() =>
      expect(deleteSpy).toHaveBeenCalledWith("ws-1", "f-1"),
    );

    await expectNoA11yViolations(container);
  });
});
