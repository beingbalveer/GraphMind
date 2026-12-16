import React from "react";
import { act, render, screen, waitFor, within } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";
import type { ConversationTree, TreeNode } from "@graphmind/shared";

const defaultChatStreamState = {
  tree: null as ConversationTree | null,
  activeMessages: [] as TreeNode[],
  isStreaming: false,
  streamingNodeId: null,
  error: null as string | null,
  activeBranch: null,
  setBranchContext: vi.fn(),
  clearBranchContext: vi.fn(),
  switchBranch: vi.fn(),
  clearError: vi.fn(),
  sendMessage: vi.fn(),
  retryLastMessage: vi.fn(),
  regenerateResponse: vi.fn(),
  editUserMessage: vi.fn(),
  stopStreaming: vi.fn(),
  clearMessages: vi.fn(),
  deleteBranch: vi.fn(),
  updateNodeMetadata: vi.fn(),
  loadTree: vi.fn(),
};
const mockUseChatStream = vi.fn(() => ({ ...defaultChatStreamState }));
vi.mock("@/hooks/useChatStream", () => ({
  useChatStream: () => mockUseChatStream(),
}));
const mockPush = vi.fn();
const mockReplace = vi.fn();
const routeState = vi.hoisted(() => ({ path: "/w/ws_test/chat/c1" }));
const emptySearchParams = new URLSearchParams();
vi.mock("next/navigation", () => ({
  usePathname: () => routeState.path,
  useRouter: () => ({ push: mockPush, replace: mockReplace }),
  useSearchParams: () => emptySearchParams,
}));
vi.mock("@/context/AuthContext", () => ({
  useAuth: () => ({ logout: vi.fn(), user: null }),
}));
vi.mock("@/hooks/useRoadmap", () => ({
  useRoadmap: () => ({
    view: null,
    loading: false,
    error: null,
    refresh: vi.fn(),
    updateProgress: vi.fn(),
  }),
}));
vi.mock("@/lib/workspaceApi", async (importOriginal) => {
  const actual = await importOriginal<typeof import("@/lib/workspaceApi")>();
  return {
    ...actual,
    fetchWorkspace: vi.fn(async () => ({ id: "ws_test", name: "Test workspace" })),
    fetchGraphSnapshot: vi.fn(async () => null),
    fetchWorkspaceChats: vi.fn(async () => []),
    deleteWorkspaceChat: vi.fn(async () => true),
  };
});
vi.mock("@/lib/apiClient", async (importOriginal) => {
  const actual = await importOriginal<typeof import("@/lib/apiClient")>();
  return {
    ...actual,
    apiFetch: vi.fn(),
    apiClient: {
      get: vi.fn(async () => []),
      post: vi.fn(async () => null),
      patch: vi.fn(async () => null),
      delete: vi.fn(async () => null),
    },
  };
});
vi.mock("@/lib/flashcardApi", () => ({
  listWorkspaceFlashcards: vi.fn(async () => [
    {
      id: "card_1",
      workspaceId: "ws_test",
      sourceNodeId: "a1",
      question: "What is WAL?",
      answer: "Write-Ahead Logging.",
      position: 0,
      createdAt: "2026-12-15T00:00:00Z",
      updatedAt: "2026-12-15T00:00:00Z",
    },
  ]),
  listNodeFlashcards: vi.fn(async () => []),
  generateNodeFlashcards: vi.fn(async () => []),
  updateNodeFlashcard: vi.fn(),
  deleteNodeFlashcard: vi.fn(),
}));
vi.mock("@/components/roadmap/RoadmapCanvas", () => ({
  RoadmapCanvas: () => <div>Curriculum canvas</div>,
}));
vi.mock("@/components/canvas/GraphCanvas", () => ({
  GraphCanvas: () => (
    <div data-testid="graph-canvas-mock">
      <div data-canvas-node-wrapper="root">
        <button data-canvas-node-card="root" type="button">
          Root card
        </button>
      </div>
      <div data-canvas-node-wrapper="a1">
        <button data-canvas-node-card="a1" type="button">
          Answer card
        </button>
      </div>
    </div>
  ),
}));

import { ChatContainer } from "../ChatContainer";

const tree: ConversationTree = {
  id: "tree-1",
  rootNodeId: "root",
  activeNodeId: "a1",
  createdAt: "2026-12-15T00:00:00Z",
  updatedAt: "2026-12-15T00:00:00Z",
  nodes: {
    root: {
      id: "root",
      parentId: null,
      childrenIds: ["a1"],
      role: "user",
      content: "What is WAL?",
      createdAt: "2026-12-15T00:00:00Z",
    },
    a1: {
      id: "a1",
      parentId: "root",
      childrenIds: [],
      role: "assistant",
      content: "Write-Ahead Logging keeps changes durable.",
      createdAt: "2026-12-15T00:01:00Z",
    },
  },
};

type KeyOptions = Omit<KeyboardEventInit, "key"> & { target?: EventTarget };

function key(keyValue: string, options: KeyOptions = {}) {
  const { target, ...init } = options;
  const event = new KeyboardEvent("keydown", {
    key: keyValue,
    bubbles: true,
    cancelable: true,
    ...init,
  });
  act(() => {
    (target ?? window).dispatchEvent(event);
  });
  return event;
}

let sendMessage: ReturnType<typeof vi.fn>;
let switchBranch: ReturnType<typeof vi.fn>;

beforeEach(() => {
  vi.clearAllMocks();
  mockPush.mockReset();
  mockReplace.mockReset();
  routeState.path = "/w/ws_test/chat/c1";
  sendMessage = vi.fn(async () => null);
  switchBranch = vi.fn();
  mockUseChatStream.mockReturnValue({
    ...defaultChatStreamState,
    tree,
    activeMessages: [tree.nodes.root, tree.nodes.a1],
    sendMessage,
    switchBranch,
  });
});

describe("ChatContainer keyboard-first navigation wiring", () => {
  it("focuses the composer with Space and opens the command palette search with /", async () => {
    render(<ChatContainer initialWorkspaceId="ws_test" initialChatId="c1" />);
    const input = await screen.findByPlaceholderText(
      "Message GraphMind, attach code or paste images...",
    );
    expect(input).not.toHaveFocus();
    key(" ");
    expect(input).toHaveFocus();

    key("/");
    const search = await screen.findByPlaceholderText(
      "Search conversation nodes or type a command...",
    );
    await waitFor(() => expect(search).toHaveFocus());
  });

  it("does not trigger shortcuts while typing in the composer", async () => {
    render(<ChatContainer initialWorkspaceId="ws_test" initialChatId="c1" />);
    const input = await screen.findByPlaceholderText(
      "Message GraphMind, attach code or paste images...",
    );
    input.focus();
    key("/", { target: input });
    key("f", { metaKey: true, target: input });
    key("q", { metaKey: true, target: input });
    key("r", { metaKey: true, target: input });
    expect(
      screen.queryByPlaceholderText("Search conversation nodes or type a command..."),
    ).not.toBeInTheDocument();
    expect(screen.queryByRole("dialog", { name: "Study response" })).not.toBeInTheDocument();
    expect(screen.queryByRole("dialog", { name: "Revision queue" })).not.toBeInTheDocument();
    expect(sendMessage).not.toHaveBeenCalled();
  });

  it("starts the existing quiz prompt on the selected node with Mod+Q", async () => {
    render(<ChatContainer initialWorkspaceId="ws_test" initialChatId="c1" />);
    await screen.findByPlaceholderText(
      "Message GraphMind, attach code or paste images...",
    );
    key("q", { metaKey: true });
    await waitFor(() => expect(sendMessage).toHaveBeenCalledTimes(1));
    const [prompt, , , options] = sendMessage.mock.calls[0];
    expect(prompt).toContain("active-recall check");
    expect(options.branchOverride).toMatchObject({ parentNodeId: "a1" });
  });

  it("opens flashcards for the nearest assistant node with Mod+F", async () => {
    render(<ChatContainer initialWorkspaceId="ws_test" initialChatId="c1" />);
    await screen.findByPlaceholderText(
      "Message GraphMind, attach code or paste images...",
    );
    key("f", { metaKey: true });
    expect(await screen.findByRole("dialog", { name: "Study response" })).toBeVisible();
  });

  it("opens the persisted revision queue with Mod+R", async () => {
    render(<ChatContainer initialWorkspaceId="ws_test" initialChatId="c1" />);
    await screen.findByPlaceholderText(
      "Message GraphMind, attach code or paste images...",
    );
    key("r", { metaKey: true });
    expect(await screen.findByRole("dialog", { name: "Revision queue" })).toBeVisible();
    expect(
      await within(screen.getByRole("dialog", { name: "Revision queue" })).findByText("What is WAL?"),
    ).toBeVisible();
  });


  it("opens the composer from canvas on the selected node with Space", async () => {
    routeState.path = "/w/ws_test/chat/c1/canvas";
    render(
      <ChatContainer
        initialWorkspaceId="ws_test"
        initialChatId="c1"
        initialViewMode="canvas"
      />,
    );
    await screen.findByText("Test workspace");
    await screen.findByRole("button", { name: "Answer card" });
    key(" ");
    await waitFor(() => expect(switchBranch).toHaveBeenCalledWith("a1"));
    expect(mockPush).toHaveBeenCalledWith("/w/ws_test/chat/c1?node=a1", {
      scroll: false,
    });
    const input = await screen.findByPlaceholderText(
      "Message GraphMind, attach code or paste images...",
    );
    await waitFor(() => expect(input).toHaveFocus());
  });

  it("cycles canvas node focus with Tab and Shift+Tab", async () => {
    routeState.path = "/w/ws_test/chat/c1/canvas";
    render(
      <ChatContainer
        initialWorkspaceId="ws_test"
        initialChatId="c1"
        initialViewMode="canvas"
      />,
    );
    await screen.findByText("Test workspace");
    const rootCard = await screen.findByRole("button", { name: "Root card" });
    const answerCard = screen.getByRole("button", { name: "Answer card" });
    rootCard.focus();
    expect(rootCard).toHaveFocus();
    key("Tab");
    expect(answerCard).toHaveFocus();
    key("Tab");
    expect(rootCard).toHaveFocus();
    key("Tab", { shiftKey: true });
    expect(answerCard).toHaveFocus();
  });
});
describe("ChatContainer smart prompt suggestions", () => {
  it("derives chips from conversation state and performs real branch actions", async () => {
    render(<ChatContainer initialWorkspaceId="ws_test" initialChatId="c1" />);
    const group = await screen.findByRole("group", { name: "Suggested prompts" });
    expect(group).toBeVisible();
    expect(within(group).getByRole("button", { name: "Quiz me" })).toBeVisible();
    expect(within(group).getByRole("button", { name: "Summarize this branch" })).toBeVisible();
    expect(within(group).getByRole("button", { name: "Generate flashcards" })).toBeVisible();

    act(() => {
      within(group).getByRole("button", { name: "Summarize this branch" }).click();
    });
    await waitFor(() => expect(sendMessage).toHaveBeenCalledTimes(1));
    const [prompt, , , options] = sendMessage.mock.calls[0];
    expect(prompt).toContain("Summarize this branch");
    expect(options.branchOverride).toMatchObject({ parentNodeId: "a1" });

    act(() => {
      within(group).getByRole("button", { name: "Generate flashcards" }).click();
    });
    expect(await screen.findByRole("dialog", { name: "Study response" })).toBeVisible();
  });

  it("hides suggestion chips while streaming", async () => {
    mockUseChatStream.mockReturnValue({
      ...defaultChatStreamState,
      tree,
      activeMessages: [tree.nodes.root, tree.nodes.a1],
      isStreaming: true,
      sendMessage,
      switchBranch,
    });
    render(<ChatContainer initialWorkspaceId="ws_test" initialChatId="c1" />);
    await screen.findByPlaceholderText(
      "Message GraphMind, attach code or paste images...",
    );
    expect(
      screen.queryByRole("group", { name: "Suggested prompts" }),
    ).not.toBeInTheDocument();
  });
});
