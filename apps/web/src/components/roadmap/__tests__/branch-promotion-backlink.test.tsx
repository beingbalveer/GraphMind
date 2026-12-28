import { readFileSync } from "node:fs";
import path from "node:path";
import { useState } from "react";
import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { beforeEach, expect, it, vi } from "vitest";
import { TopicBriefDrawer } from "../TopicBriefDrawer";
import { RoadmapWorkspace } from "../RoadmapWorkspace";
import { BranchPromotionModal } from "../BranchPromotionModal";
import { curriculumFixture } from "./fixtures";
import { buildNodeUrl } from "@/lib/urls";
import { readTopicBrief, listTopicSessions } from "@/lib/roadmapApi";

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
  readRoadmap: vi.fn(),
  requestRoadmapPromotion: vi.fn(),
}));

beforeEach(() => {
  vi.clearAllMocks();
  const view = curriculumFixture();
  vi.mocked(readTopicBrief).mockResolvedValue({
    item: view.candidate.items.find((i) => i.id === "chosen")!,
    resources: [],
    prerequisites: [],
    progress: { topicId: "chosen", status: "not_started", completedAt: null },
    defaultChatId: null,
    latestCheck: null,
  });
  vi.mocked(listTopicSessions).mockResolvedValue({ sessions: [] });
});

it("promoted topic backlinks to the exact persistent source branch via buildNodeUrl", async () => {
  const view = curriculumFixture();
  view.origins = [
    {
      topicId: "chosen",
      creationRevisionId: "proposal",
      sourceWorkspaceId: "ws",
      sourceChatId: "source-root",
      sourceNodeId: "branch-leaf",
      sourceTitle: "A useful exploration",
      sourceExcerpt: "A persisted explanation worth keeping.",
      unavailable: false,
    },
  ];
  render(
    <TopicBriefDrawer
      view={view}
      topicId="chosen"
      onClose={vi.fn()}
      onProgress={vi.fn()}
    />,
  );

  await screen.findByRole("heading", { name: "chosen" });
  expect(await screen.findByText("Added from exploration")).toBeVisible();
  expect(screen.getByText("A useful exploration")).toBeVisible();
  expect(screen.getByText("A persisted explanation worth keeping.")).toBeVisible();

  fireEvent.click(screen.getByRole("button", { name: "Open source branch" }));
  expect(push).toHaveBeenCalledWith(
    buildNodeUrl("ws", "source-root", "branch-leaf"),
  );
});

it("shows an honest state and no link when the source branch was removed", async () => {
  const view = curriculumFixture();
  view.origins = [
    {
      topicId: "chosen",
      creationRevisionId: "proposal",
      sourceWorkspaceId: "ws",
      sourceChatId: null,
      sourceNodeId: null,
      sourceTitle: "A deleted exploration",
      sourceExcerpt: "",
      unavailable: true,
    },
  ];
  render(
    <TopicBriefDrawer
      view={view}
      topicId="chosen"
      onClose={vi.fn()}
      onProgress={vi.fn()}
    />,
  );

  await screen.findByRole("heading", { name: "chosen" });
  await waitFor(() =>
    expect(
      screen.getByText("The source conversation is no longer available."),
    ).toBeVisible(),
  );
  expect(
    screen.queryByRole("button", { name: "Open source branch" }),
  ).not.toBeInTheDocument();
});

it("does not attach source provenance to topics that were not promoted", async () => {
  const view = curriculumFixture();
  view.origins = [
    {
      topicId: "other",
      creationRevisionId: "proposal",
      sourceWorkspaceId: "ws",
      sourceChatId: "source-root",
      sourceNodeId: "branch-leaf",
      sourceTitle: "Unrelated exploration",
      sourceExcerpt: "Belongs to another topic.",
      unavailable: false,
    },
  ];
  render(
    <TopicBriefDrawer
      view={view}
      topicId="chosen"
      onClose={vi.fn()}
      onProgress={vi.fn()}
    />,
  );

  await screen.findByRole("heading", { name: "chosen" });
  expect(screen.queryByText("Added from exploration")).not.toBeInTheDocument();
  expect(
    screen.queryByRole("button", { name: "Open source branch" }),
  ).not.toBeInTheDocument();
});

function DrawerHarness({ view }: { view: ReturnType<typeof curriculumFixture> }) {
  const [topicId, setTopicId] = useState<string | null>(null);
  return (
    <>
      <button type="button" onClick={() => setTopicId("chosen")}>
        Open brief
      </button>
      <TopicBriefDrawer
        view={view}
        topicId={topicId}
        onClose={() => setTopicId(null)}
        onProgress={vi.fn()}
      />
    </>
  );
}

it("focuses inside the learning brief drawer, closes with Escape, and restores opener focus", async () => {
  const user = userEvent.setup({ pointerEventsCheck: 0 });
  render(<DrawerHarness view={curriculumFixture()} />);

  const opener = screen.getByRole("button", { name: "Open brief" });
  opener.focus();
  await user.keyboard("{Enter}");

  const dialog = await screen.findByRole("dialog", { name: "Learning brief" });
  expect(dialog).toBeVisible();
  expect(dialog).toHaveClass(
    "fixed",
    "inset-y-0",
    "right-0",
    "w-full",
    "sm:w-[480px]",
    "md:w-[540px]",
    "lg:w-[580px]",
    "bg-surface",
    "text-foreground",
  );
  await waitFor(() => expect(dialog.contains(document.activeElement)).toBe(true));

  await user.keyboard("{Escape}");
  await waitFor(() =>
    expect(screen.queryByRole("dialog", { name: "Learning brief" })).not.toBeInTheDocument(),
  );
  expect(opener).toHaveFocus();
});

function PromotionHarness({ view }: { view: ReturnType<typeof curriculumFixture> }) {
  const [open, setOpen] = useState(false);
  return (
    <>
      <button type="button" onClick={() => setOpen(true)}>
        Add branch
      </button>
      <BranchPromotionModal
        view={view}
        sourceChatId="source-chat"
        sourceNodeId="branch-leaf"
        sourceTitle="Branch exploration"
        sourceExcerpt="A meaningful saved explanation."
        isOpen={open}
        onClose={() => setOpen(false)}
        onSaved={vi.fn()}
      />
    </>
  );
}

it("focuses inside the promotion modal, uses the responsive dialog surface, and restores focus on Escape", async () => {
  const user = userEvent.setup({ pointerEventsCheck: 0 });
  render(<PromotionHarness view={curriculumFixture()} />);

  const opener = screen.getByRole("button", { name: "Add branch" });
  opener.focus();
  await user.keyboard("{Enter}");

  const dialog = await screen.findByRole("dialog", { name: "Add to roadmap" });
  expect(dialog).toBeVisible();
  expect(dialog).toHaveClass("w-full", "max-w-lg", "bg-surface", "text-foreground");
  expect(dialog.querySelector(".h-13")).not.toBeNull();
  await waitFor(() => expect(dialog.contains(document.activeElement)).toBe(true));

  await user.keyboard("{Escape}");
  await waitFor(() =>
    expect(screen.queryByRole("dialog", { name: "Add to roadmap" })).not.toBeInTheDocument(),
  );
  expect(opener).toHaveFocus();
});

it("keeps read-only topic briefs readable without mutation controls", async () => {
  const view = { ...curriculumFixture(), canWrite: false };
  render(
    <TopicBriefDrawer
      view={view}
      topicId="chosen"
      onClose={vi.fn()}
      onProgress={vi.fn()}
      onSaved={vi.fn()}
    />,
  );

  await screen.findByRole("heading", { name: "chosen" });
  expect(screen.queryByRole("button", { name: "Start learning" })).not.toBeInTheDocument();
  expect(screen.queryByRole("button", { name: "Continue lesson" })).not.toBeInTheDocument();
  expect(screen.queryByRole("button", { name: "Mark completed" })).not.toBeInTheDocument();
  fireEvent.click(screen.getByRole("button", { name: "Learning details" }));
  expect(screen.queryByRole("button", { name: "Edit topic" })).not.toBeInTheDocument();
  expect(
    screen.queryByRole("button", { name: "Start a new lesson conversation" }),
  ).not.toBeInTheDocument();
});

it("hides roadmap editing actions for read-only views", () => {
  render(
    <RoadmapWorkspace
      view={{ ...curriculumFixture(), canWrite: false }}
      mode="page"
      onOpenTopic={vi.fn()}
      onSaved={vi.fn()}
    />,
  );

  expect(screen.queryByRole("button", { name: "Roadmap actions" })).not.toBeInTheDocument();
});

it("keeps unified roadmap and chat surfaces on semantic light/dark tokens", () => {
  const css = readFileSync(path.resolve(process.cwd(), "src/app/globals.css"), "utf8");
  const rootBlock = css.match(/:root\s*\{([\s\S]*?)\n\s*\}/)?.[1] ?? "";
  const darkBlock = css.match(/\.dark\s*\{([\s\S]*?)\n\s*\}/)?.[1] ?? "";
  for (const token of [
    "background",
    "foreground",
    "surface",
    "surface-hover",
    "foreground-muted",
    "border",
    "border-subtle",
    "primary",
    "primary-foreground",
    "destructive",
    "success",
    "warning",
    "info",
    "overlay",
  ]) {
    expect(rootBlock, `:root must define --${token}`).toContain(`--${token}:`);
    expect(darkBlock, `.dark must define --${token}`).toContain(`--${token}:`);
  }

  const surfaces = [
    "chat/ChatContainer.tsx",
    "chat/ChatSidebar.tsx",
    "chat/NewWorkspaceChatModal.tsx",
    "chat/SidePeekBranchSheet.tsx",
    "roadmap/RoadmapWorkspace.tsx",
    "roadmap/RoadmapHeader.tsx",
    "roadmap/RoadmapCanvas.tsx",
    "roadmap/TopicBriefDrawer.tsx",
    "roadmap/TopicRow.tsx",
    "roadmap/BranchPromotionModal.tsx",
    "roadmap/RevisionProposal.tsx",
    "roadmap/JobStatus.tsx",
    "roadmap/CapacityWarning.tsx",
    "roadmap/RevisionHistory.tsx",
    "layout/MainHeader.tsx",
    "layout/WorkspaceShell.tsx",
  ];
  const forbiddenPalette =
    /\b(?:bg|text|border|ring|stroke|fill)-(?:white\b|black\b|(?:zinc|slate|gray|neutral|stone|red|rose|orange|amber|yellow|lime|green|emerald|teal|cyan|sky|blue|indigo|violet|purple|fuchsia|pink)-)/;
  const literalColor = /#[0-9a-f]{3,8}\b|rgba?\(/i;
  const semanticToken =
    /\b(?:bg|text|border|ring)-(?:background|surface|muted|primary|foreground|border|success|warning|destructive|info)\b/;

  for (const relativePath of surfaces) {
    const source = readFileSync(
      path.resolve(process.cwd(), `src/components/${relativePath}`),
      "utf8",
    );
    expect(source, `${relativePath} must not hardcode palette classes`).not.toMatch(
      forbiddenPalette,
    );
    expect(source, `${relativePath} must not hardcode literal colors`).not.toMatch(
      literalColor,
    );
    expect(source, `${relativePath} must use semantic tokens`).toMatch(semanticToken);
  }
});
