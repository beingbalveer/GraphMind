import { readFileSync } from "node:fs";
import path from "node:path";
import { act, render, screen, fireEvent, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it, vi, beforeEach } from "vitest";

const defaultChatStreamState = {
  tree: null,
  activeMessages: [],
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
  insertPersistedNode: vi.fn(),
  loadTree: vi.fn((tree: unknown) => {
    streamTreeForTest = tree;
  }),
};

let streamTreeForTest: unknown = null;
const mockUseChatStream = vi.fn(() => ({ ...defaultChatStreamState, tree: streamTreeForTest }));

vi.mock("@/hooks/useChatStream", () => ({
  useChatStream: () => mockUseChatStream(),
}));

const mockPush = vi.fn();
const mockReplace = vi.fn();
const searchParamsCache = vi.hoisted(() => ({
  key: "",
  params: new URLSearchParams(),
}));

vi.mock("next/navigation", () => ({
  usePathname: () => roadmapState.path,
  useRouter: () => ({ push: mockPush, replace: mockReplace }),
  useSearchParams: () => {
    if (searchParamsCache.key !== roadmapState.search) {
      searchParamsCache.key = roadmapState.search;
      searchParamsCache.params = new URLSearchParams(roadmapState.search);
    }
    return searchParamsCache.params;
  },
}));

vi.mock("@/context/AuthContext", () => ({
  useAuth: () => ({ logout: vi.fn(), user: null }),
}));

vi.mock("@/lib/workspaceApi", async (importOriginal) => {
  const actual = await importOriginal<typeof import("@/lib/workspaceApi")>();

  return {
    ...actual,
    fetchWorkspace: vi.fn(async () => ({
      id: "ws_test",
      name: "Test workspace",
    })),
    fetchGraphSnapshot: vi.fn(async () => ({
      workspace: { id: "ws_test", name: "Test workspace" },
    })),
    fetchWorkspaceChats: vi.fn(async () => []),
    deleteWorkspaceChat: vi.fn(async () => true),
  };
});

const apiFetchMock = vi.hoisted(() => vi.fn());
const apiClientMock = vi.hoisted(() => ({
  get: vi.fn(async () => []),
  post: vi.fn(async () => null),
  patch: vi.fn(async () => null),
  delete: vi.fn(async () => null),
}));
vi.mock("@/lib/apiClient", async (importOriginal) => {
  const actual = await importOriginal<typeof import("@/lib/apiClient")>();
  return { ...actual, apiFetch: apiFetchMock, apiClient: apiClientMock };
});

import { ChatContainer } from "../ChatContainer";
import { curriculumFixture } from "@/components/roadmap/__tests__/fixtures";
import { buildCanvasUrl, buildChatUrl, buildWorkspaceUrl } from "@/lib/urls";
import {
  deleteWorkspaceChat,
  fetchGraphSnapshot,
  fetchWorkspaceChats,
} from "@/lib/workspaceApi";
const roadmapState = vi.hoisted(() => ({
  path: "/w/ws_test",
  search: "",
  view: null as import("@/lib/roadmapTypes").CurriculumView | null,
  loading: false,
  error: null as Error | null,
}));
vi.mock("@/hooks/useRoadmap", () => ({
  useRoadmap: () => ({
    ...roadmapState,
    refresh: vi.fn(),
    updateProgress: vi.fn(),
  }),
}));
vi.mock("@/components/roadmap/RoadmapCanvas", () => ({
  RoadmapCanvas: () => <div>Curriculum canvas</div>,
}));
vi.mock("@/components/canvas/GraphCanvas", () => ({
  GraphCanvas: () => <div>Conversation canvas</div>,
}));

describe("ChatContainer canonical composition", () => {
  it("constrains the conversation column and keeps the composer at the bottom", () => {
    render(
      <ChatContainer initialWorkspaceId="ws_test" initialViewMode="chat" />,
    );

    expect(screen.getByTestId("chat-content-column")).toHaveClass(
      "max-w-[var(--chat-content-max)]",
    );
    expect(screen.getByTestId("chat-composer-shell")).toBeVisible();
  });

  it("keeps contextual mastery outside the answer body", () => {
    render(
      <ChatContainer initialWorkspaceId="ws_test" initialViewMode="chat" />,
    );

    expect(
      screen.getByRole("button", { name: "Open right panel" }),
    ).toBeVisible();
    expect(
      screen.queryByText("Mastery", { selector: "article *" }),
    ).not.toBeInTheDocument();
  });

  beforeEach(() => {
    vi.clearAllMocks();
    mockPush.mockReset();
    mockReplace.mockReset();
    streamTreeForTest = null;
    mockUseChatStream.mockReturnValue({ ...defaultChatStreamState });
    roadmapState.path = "/w/ws_test";
    roadmapState.view = null;
    roadmapState.loading = false;
    roadmapState.error = null;
    vi.unstubAllEnvs();
  });

  it("saves a new root before the fast snapshot activates its prepared response", async () => {
    vi.stubEnv("NEXT_PUBLIC_ROADMAP_GENERATOR_ENABLED", "true");
    roadmapState.view = { ...curriculumFixture(), workspaceId: "ws_test" };
    roadmapState.path = "/w/ws_test";
    apiFetchMock.mockResolvedValue({
      id: "new-root", workspaceId: "ws_test", parentId: null, role: "user",
      content: "Explain topic one", metadata: { roadmapTopicIds: ["chosen"] },
      positionX: 0, positionY: 0, createdAt: "now", updatedAt: "now",
    });
    vi.mocked(fetchGraphSnapshot).mockResolvedValueOnce({
      workspace: { id: "ws_test", name: "Test workspace" } as never,
      rootNodeId: "new-root",
      nodes: [{
        id: "new-root", workspaceId: "ws_test", parentId: null, role: "user",
        content: "Explain topic one", metadata: { roadmapTopicIds: ["chosen"] },
        positionX: 0, positionY: 0, createdAt: "now", updatedAt: "now",
      }],
      edges: [],
    });
    const sendMessage = vi.fn(async (..._args: unknown[]) => ({
      assistantNodeId: "answer", content: "A useful answer", responseState: "completed" as const,
    }));
    mockUseChatStream.mockImplementation(() => ({
      ...defaultChatStreamState,
      tree: streamTreeForTest,
      sendMessage,
    }));

    render(<ChatContainer initialWorkspaceId="ws_test" />);
    fireEvent.click(await screen.findByRole("button", { name: "New Chat" }));
    fireEvent.change(screen.getByLabelText("Your first message"), {
      target: { value: "Explain topic one" },
    });
    fireEvent.click(screen.getByRole("checkbox", { name: "Include chosen in conversation context" }));
    fireEvent.click(screen.getByRole("button", { name: "Start chat" }));

    await waitFor(() => expect(sendMessage).toHaveBeenCalledTimes(1));
    const options = (sendMessage.mock.calls[0] as unknown[] | undefined)?.[3];
    expect(options).toMatchObject({
      preparedUserMessageId: "new-root",
      roadmapTopicIds: ["chosen"],
    });
    expect(apiFetchMock.mock.invocationCallOrder[0]).toBeLessThan(sendMessage.mock.invocationCallOrder[0]);
    expect(fetchGraphSnapshot).toHaveBeenCalledWith("ws_test", "new-root");

    // Acceptance 1: First text is NOT in URL
    expect(mockPush).toHaveBeenCalledWith("/w/ws_test/chat/new-root", { scroll: false });
    const pushedUrl = mockPush.mock.calls[0][0];
    expect(pushedUrl).not.toContain("?");
    expect(pushedUrl).not.toContain("Explain");
  });

  it("does not start the stream or save an assistant when the first root cannot be saved", async () => {
    vi.stubEnv("NEXT_PUBLIC_ROADMAP_GENERATOR_ENABLED", "true");
    roadmapState.view = { ...curriculumFixture(), workspaceId: "ws_test" };
    roadmapState.path = "/w/ws_test";
    apiFetchMock.mockRejectedValue(new Error("Root save failed"));
    const sendMessage = vi.fn();
    mockUseChatStream.mockImplementation(() => ({
      ...defaultChatStreamState,
      tree: streamTreeForTest,
      sendMessage,
    }));

    render(<ChatContainer initialWorkspaceId="ws_test" />);
    fireEvent.click(await screen.findByRole("button", { name: "New Chat" }));
    fireEvent.change(screen.getByLabelText("Your first message"), {
      target: { value: "Start with a failed save" },
    });
    fireEvent.click(screen.getByRole("button", { name: "Start chat" }));

    expect(await screen.findByRole("alert")).toHaveTextContent("Root save failed");
    expect(sendMessage).not.toHaveBeenCalled();
    const persistenceCalls = apiFetchMock.mock.calls.filter(
      ([url]) => !String(url).includes("/reviews/"),
    );
    expect(persistenceCalls).toHaveLength(1);
    expect(fetchGraphSnapshot).not.toHaveBeenCalled();
  });

  it("renders starter prompt buttons without raw buttons and allows clicking them", () => {
    render(
      <ChatContainer initialWorkspaceId="ws_test" initialViewMode="chat" />,
    );

    const starterBtn = screen.getByRole("button", {
      name: /Explain LangGraph & State Machines/i,
    });
    expect(starterBtn).toBeVisible();
    fireEvent.click(starterBtn);
  });

  it("renders stream error inline feedback with retry and dismiss actions", () => {
    const retryMock = vi.fn();
    const clearErrorMock = vi.fn();
    mockUseChatStream.mockReturnValue({
      ...defaultChatStreamState,
      error: "Connection timeout while streaming",
      retryLastMessage: retryMock,
      clearError: clearErrorMock,
    });

    render(
      <ChatContainer initialWorkspaceId="ws_test" initialViewMode="chat" />,
    );

    const alert = screen.getByText("Stream error").closest('[role="alert"]');
    expect(alert).not.toBeNull();
    expect(alert).toHaveTextContent("Connection timeout while streaming");

    const retryBtn = screen.getByRole("button", { name: "Retry" });
    const dismissBtn = screen.getByRole("button", { name: "Dismiss" });

    fireEvent.click(retryBtn);
    expect(retryMock).toHaveBeenCalled();

    fireEvent.click(dismissBtn);
    expect(clearErrorMock).toHaveBeenCalled();
  });

  it("keeps ChatContainer styles on semantic color tokens and uses no raw buttons", () => {
    const source = readFileSync(
      path.resolve(process.cwd(), "src/components/chat/ChatContainer.tsx"),
      "utf8",
    );

    expect(source).not.toMatch(/\b(?:bg|text|border|ring)-(?:white|zinc)-/);
    expect(source).not.toMatch(/<button\b/);
  });

  it("renders the active conversation title in breadcrumbs", () => {
    render(
      <ChatContainer initialWorkspaceId="ws_test" initialViewMode="chat" />,
    );

    const breadcrumbs = screen.getByRole("navigation", {
      name: "Branch lineage",
    });
    expect(breadcrumbs).toHaveTextContent("New Chat");
  });
});

describe("Roadmap shell routing", () => {
  beforeEach(() => {
    vi.stubEnv("NEXT_PUBLIC_ROADMAP_GENERATOR_ENABLED", "true");
    roadmapState.view = { ...curriculumFixture(), workspaceId: "ws_test" };
  });
  it("renders roadmap landing instead of empty chat", () => {
    render(<ChatContainer initialWorkspaceId="ws_test" />);
    expect(screen.getByRole("heading", { name: "Drawing" })).toBeVisible();
    expect(screen.queryByTestId("chat-composer-shell")).not.toBeInTheDocument();
  });
  it("uses only the published anchor for curriculum canvas", () => {
    roadmapState.path = "/w/ws_test/chat/anchor/canvas";
    render(
      <ChatContainer
        initialWorkspaceId="ws_test"
        initialChatId="anchor"
        initialViewMode="canvas"
      />,
    );
    expect(screen.getByText("Curriculum canvas")).toBeVisible();
  });
  it("shows loading without empty chat flash", () => {
    roadmapState.path = "/w/ws_test";
    roadmapState.view = null;
    roadmapState.loading = true;
    render(<ChatContainer initialWorkspaceId="ws_test" />);
    expect(screen.getByText("Loading roadmap…")).toBeVisible();
    expect(screen.queryByTestId("chat-composer-shell")).not.toBeInTheDocument();
  });

  it("continues a general chat without sending archived roadmap topic IDs", async () => {
    vi.stubEnv("NEXT_PUBLIC_ROADMAP_GENERATOR_ENABLED", "true");
    roadmapState.path = "/w/ws_test/chat/general-root";
    const view = { ...curriculumFixture(), workspaceId: "ws_test" };
    view.candidate.items.find((item) => item.id === "chosen")!.participation = "archived";
    roadmapState.view = view;
    const root = {
      id: "general-root", role: "user" as const, content: "Explore this", parentId: null,
      childrenIds: [], metadata: { roadmapTopicIds: ["chosen"] },
    };
    const sendMessage = vi.fn(async (..._args: unknown[]) => null);
    mockUseChatStream.mockReturnValue({
      ...defaultChatStreamState,
      tree: {
        id: "tree", rootNodeId: root.id, activeNodeId: root.id,
        nodes: { [root.id]: root }, createdAt: "now", updatedAt: "now",
      } as never,
      sendMessage,
    });

    render(<ChatContainer initialWorkspaceId="ws_test" initialChatId="general-root" />);
    const input = await screen.findByPlaceholderText("Message GraphMind, attach code or paste images...");
    fireEvent.change(input, { target: { value: "Continue without archived context" } });
    fireEvent.click(screen.getByRole("button", { name: "Send message" }));

    await waitFor(() => expect(sendMessage).toHaveBeenCalledTimes(1));
    const options = (sendMessage.mock.calls[0] as unknown[] | undefined)?.[3];
    expect(options).toMatchObject({ roadmapTopicIds: [] });
  });
});

it("keeps conversation-only creation actions out of curriculum landing", () => {
  vi.stubEnv("NEXT_PUBLIC_ROADMAP_GENERATOR_ENABLED", "true");
  roadmapState.view = { ...curriculumFixture(), workspaceId: "ws_test", canWrite: false };
  roadmapState.path = "/w/ws_test";
  render(<ChatContainer initialWorkspaceId="ws_test" />);
  expect(
    screen.queryByRole("button", { name: "New Chat" }),
  ).not.toBeInTheDocument();
});

it("does not show generic mastery recommendations in a roadmap topic lesson", () => {
  roadmapState.path = "/w/ws_test/chat/tutor";
  roadmapState.view = { ...curriculumFixture(), workspaceId: "ws_test" };
  mockUseChatStream.mockReturnValue({
    ...defaultChatStreamState,
    tree: {
      id: "tree",
      rootNodeId: "tutor",
      activeNodeId: "tutor",
      nodes: {
        tutor: {
          id: "tutor",
          role: "user",
          content: "Teach me",
          metadata: { topicSessionId: "lesson" },
          childrenIds: [],
          parentId: null,
        },
      },
      createdAt: "now",
      updatedAt: "now",
    } as never,
  });
  render(<ChatContainer initialWorkspaceId="ws_test" initialChatId="tutor" />);
  expect(screen.getByTestId("main-header")).toBeVisible();
  expect(screen.getByText("Teach me")).toBeVisible();
  expect(screen.queryByRole("button", { name: "Back to roadmap" })).not.toBeInTheDocument();
  expect(screen.queryByText("Learning details")).not.toBeInTheDocument();
  expect(screen.queryByRole("button", { name: "Mark completed" })).not.toBeInTheDocument();
  expect(
    screen.queryByRole("button", { name: "Open right panel" }),
  ).not.toBeInTheDocument();
});

describe("LSI-017 Standalone workspace chats", () => {
  it("survives refresh when only root node exists and allows resuming the response", async () => {
    roadmapState.path = "/w/ws_test/chat/root-survivor";
    const root = {
      id: "root-survivor",
      role: "user" as const,
      content: "Explain async context managers",
      parentId: null,
      childrenIds: [],
      metadata: {},
    };
    const sendMessage = vi.fn(async (..._args: unknown[]) => null);
    mockUseChatStream.mockReturnValue({
      ...defaultChatStreamState,
      tree: {
        id: "tree",
        rootNodeId: root.id,
        activeNodeId: root.id,
        nodes: { [root.id]: root },
        createdAt: "now",
        updatedAt: "now",
      } as never,
      activeMessages: [root] as never,
      sendMessage,
    });

    render(<ChatContainer initialWorkspaceId="ws_test" initialChatId="root-survivor" />);

    expect(await screen.findByText("Explain async context managers")).toBeVisible();
    expect(
      screen.getByText("This saved conversation has no completed response yet."),
    ).toBeVisible();

    fireEvent.click(screen.getByRole("button", { name: "Resume response" }));

    await waitFor(() => expect(sendMessage).toHaveBeenCalledTimes(1));
    const options = (sendMessage.mock.calls[0] as unknown[] | undefined)?.[3];
    expect(options).toMatchObject({
      preparedUserMessageId: "root-survivor",
      workspaceId: "ws_test",
    });
  });

  it("keeps standalone workspace chat context independent of active topic session", async () => {
    roadmapState.path = "/w/ws_test/chat/standalone-root";
    const root = {
      id: "standalone-root",
      role: "user" as const,
      content: "Standalone question",
      parentId: null,
      childrenIds: [],
      metadata: {},
    };
    const sendMessage = vi.fn(async (..._args: unknown[]) => null);
    mockUseChatStream.mockReturnValue({
      ...defaultChatStreamState,
      tree: {
        id: "tree",
        rootNodeId: root.id,
        activeNodeId: root.id,
        nodes: { [root.id]: root },
        createdAt: "now",
        updatedAt: "now",
      } as never,
      activeMessages: [root] as never,
      sendMessage,
    });

    render(<ChatContainer initialWorkspaceId="ws_test" initialChatId="standalone-root" />);

    const input = await screen.findByPlaceholderText(
      "Message GraphMind, attach code or paste images...",
    );
    fireEvent.change(input, { target: { value: "A follow up in general chat" } });
    fireEvent.click(screen.getByRole("button", { name: "Send message" }));

    await waitFor(() => expect(sendMessage).toHaveBeenCalledTimes(1));
    const options = (sendMessage.mock.calls[0] as unknown[] | undefined)?.[3] as Record<string, unknown>;

    expect(options.topicSessionId).toBeUndefined();
    expect(options.lessonStart).toBeUndefined();
  });
});

describe("Unified roadmap workspace verification", () => {
  const workspace = {
    id: "ws_test",
    name: "Test workspace",
    createdAt: "2026-01-01T00:00:00Z",
    updatedAt: "2026-01-01T00:00:00Z",
  };
  const snapshot = (chatId: string, content: string) => ({
    workspace,
    rootNodeId: chatId,
    nodes: [
      {
        id: chatId,
        workspaceId: "ws_test",
        parentId: null,
        role: "user" as const,
        content,
        metadata: {},
        positionX: 0,
        positionY: 0,
        createdAt: "now",
        updatedAt: "now",
      },
    ],
    edges: [],
  });
  const chat = (id: string, title: string) => ({
    id,
    workspaceId: "ws_test",
    title,
    createdAt: "2026-01-01T00:00:00Z",
    updatedAt: "2026-01-01T00:00:00Z",
    nodeCount: 1,
    pinned: false,
  });

  beforeEach(() => {
    vi.clearAllMocks();
    vi.stubEnv("NEXT_PUBLIC_ROADMAP_GENERATOR_ENABLED", "true");
    mockPush.mockReset();
    mockReplace.mockReset();
    streamTreeForTest = null;
    roadmapState.path = "/w/ws_test";
    roadmapState.search = "";
    roadmapState.view = null;
    roadmapState.loading = false;
    roadmapState.error = null;
    mockUseChatStream.mockImplementation(() => ({ ...defaultChatStreamState }));
    vi.mocked(fetchGraphSnapshot).mockResolvedValue(null as never);
    vi.mocked(fetchWorkspaceChats).mockResolvedValue([]);
    vi.mocked(deleteWorkspaceChat).mockResolvedValue(true);
    apiFetchMock.mockReset();
  });

  it("syncs route-driven back/forward navigation across chat, canvas, and workspace landing", async () => {
    const loadTree = vi.fn();
    const clearMessages = vi.fn();
    mockUseChatStream.mockImplementation(() => ({
      ...defaultChatStreamState,
      loadTree,
      clearMessages,
    }));
    vi.mocked(fetchGraphSnapshot).mockResolvedValue(
      snapshot("chat-a", "Message A") as never,
    );
    roadmapState.path = "/w/ws_test/chat/chat-a";

    const { rerender } = render(
      <ChatContainer
        initialWorkspaceId="ws_test"
        initialChatId="chat-a"
        initialViewMode="chat"
      />,
    );
    await waitFor(() =>
      expect(fetchGraphSnapshot).toHaveBeenCalledWith("ws_test", "chat-a"),
    );
    await waitFor(() => expect(loadTree).toHaveBeenCalledTimes(1));

    roadmapState.path = "/w/ws_test/chat/chat-a/canvas";
    rerender(
      <ChatContainer
        initialWorkspaceId="ws_test"
        initialChatId="chat-a"
        initialViewMode="chat"
      />,
    );
    expect(await screen.findByText("Conversation canvas")).toBeVisible();
    expect(screen.getByRole("button", { name: "Switch to chat" })).toBeVisible();

    roadmapState.path = "/w/ws_test/chat/chat-a";
    rerender(
      <ChatContainer
        initialWorkspaceId="ws_test"
        initialChatId="chat-a"
        initialViewMode="chat"
      />,
    );
    await waitFor(() =>
      expect(screen.getByTestId("chat-composer-shell")).toBeVisible(),
    );

    roadmapState.path = "/w/ws_test";
    rerender(
      <ChatContainer
        initialWorkspaceId="ws_test"
        initialChatId="chat-a"
        initialViewMode="chat"
      />,
    );
    await waitFor(() => expect(clearMessages).toHaveBeenCalled());
  });

  it("switches chat and canvas through canonical route helpers", async () => {
    roadmapState.path = "/w/ws_test/chat/chat-a";
    vi.mocked(fetchGraphSnapshot).mockResolvedValue(
      snapshot("chat-a", "Message A") as never,
    );
    render(
      <ChatContainer
        initialWorkspaceId="ws_test"
        initialChatId="chat-a"
        initialViewMode="chat"
      />,
    );
    await waitFor(() =>
      expect(fetchGraphSnapshot).toHaveBeenCalledWith("ws_test", "chat-a"),
    );

    fireEvent.click(screen.getByRole("button", { name: "Switch to canvas" }));
    expect(mockPush).toHaveBeenCalledWith(buildCanvasUrl("ws_test", "chat-a"));
    expect(await screen.findByText("Conversation canvas")).toBeVisible();

    fireEvent.click(screen.getByRole("button", { name: "Switch to chat" }));
    expect(mockPush).toHaveBeenLastCalledWith(buildChatUrl("ws_test", "chat-a"));
    await waitFor(() =>
      expect(screen.getByTestId("chat-composer-shell")).toBeVisible(),
    );
  });

  it("switches roadmap List and Canvas views through the published anchor URL", async () => {
    roadmapState.view = { ...curriculumFixture(), workspaceId: "ws_test" };
    roadmapState.path = "/w/ws_test";
    const { rerender } = render(<ChatContainer initialWorkspaceId="ws_test" />);

    expect(await screen.findByRole("heading", { name: "Drawing" })).toBeVisible();
    fireEvent.click(screen.getByRole("button", { name: "Switch to canvas" }));
    expect(mockPush).toHaveBeenCalledWith(buildCanvasUrl("ws_test", "anchor"));

    roadmapState.path = "/w/ws_test/chat/anchor/canvas";
    rerender(
      <ChatContainer
        initialWorkspaceId="ws_test"
        initialChatId="anchor"
        initialViewMode="canvas"
      />,
    );
    expect(await screen.findByText("Curriculum canvas")).toBeVisible();
    fireEvent.click(screen.getByRole("button", { name: "Switch to roadmap" }));
    expect(mockPush).toHaveBeenLastCalledWith(buildWorkspaceUrl("ws_test"));
  });

  it("rejects stale chat tree responses during rapid chat switching", async () => {
    roadmapState.path = "/w/ws_test";
    vi.mocked(fetchWorkspaceChats).mockResolvedValue([
      chat("chat-a", "Alpha"),
      chat("chat-b", "Beta"),
    ]);
    const pending: Record<string, (value: unknown) => void> = {};
    vi.mocked(fetchGraphSnapshot).mockImplementation((_workspaceId, childId) =>
      new Promise((resolve) => {
        pending[childId!] = resolve as (value: unknown) => void;
      }) as never,
    );
    const loadTree = vi.fn();
    mockUseChatStream.mockImplementation(() => ({
      ...defaultChatStreamState,
      loadTree,
    }));
    render(<ChatContainer initialWorkspaceId="ws_test" />);

    const alpha = (await screen.findByText("Alpha")).closest(
      "[role='button']",
    ) as HTMLElement;
    const beta = screen.getByText("Beta").closest("[role='button']") as HTMLElement;
    fireEvent.click(alpha);
    fireEvent.click(beta);

    await waitFor(() => {
      expect(fetchGraphSnapshot).toHaveBeenCalledWith("ws_test", "chat-a");
      expect(fetchGraphSnapshot).toHaveBeenCalledWith("ws_test", "chat-b");
    });
    await act(async () => {
      pending["chat-b"](snapshot("chat-b", "Beta message"));
    });
    await waitFor(() => expect(loadTree).toHaveBeenCalledTimes(1));
    await act(async () => {
      pending["chat-a"](snapshot("chat-a", "Alpha message"));
    });

    expect(loadTree).toHaveBeenCalledTimes(1);
    expect((loadTree.mock.calls[0][0] as { rootNodeId: string }).rootNodeId).toBe(
      "chat-b",
    );
  });

  it("excludes the protected anchor and returns to roadmap landing after deleting the last visible chat", async () => {
    roadmapState.view = { ...curriculumFixture(), workspaceId: "ws_test" };
    roadmapState.path = "/w/ws_test/chat/chat-a";
    let visibleChats = [
      chat("anchor", "Protected anchor"),
      chat("chat-a", "Only general chat"),
    ];
    vi.mocked(fetchWorkspaceChats).mockImplementation(async () => visibleChats);
    vi.mocked(deleteWorkspaceChat).mockImplementation(async () => {
      visibleChats = [];
      return true;
    });
    vi.mocked(fetchGraphSnapshot).mockResolvedValue(
      snapshot("chat-a", "General message") as never,
    );
    const clearMessages = vi.fn();
    mockUseChatStream.mockImplementation(() => ({
      ...defaultChatStreamState,
      clearMessages,
    }));

    const { rerender } = render(
      <ChatContainer
        initialWorkspaceId="ws_test"
        initialChatId="chat-a"
        initialViewMode="chat"
      />,
    );
    const conversations = await screen.findByRole("region", {
      name: "Conversations",
    });
    expect(within(conversations).getByText("Only general chat")).toBeInTheDocument();
    expect(screen.queryByText("Protected anchor")).not.toBeInTheDocument();

    const user = userEvent.setup({ pointerEventsCheck: 0 });
    await user.click(screen.getByRole("button", { name: "More options" }));
    await user.click(await screen.findByRole("menuitem", { name: "Delete" }));
    const dialog = await screen.findByRole("alertdialog", {
      name: "Delete conversation",
    });
    await user.click(within(dialog).getByRole("button", { name: "Delete" }));

    await waitFor(() =>
      expect(deleteWorkspaceChat).toHaveBeenCalledWith("ws_test", "chat-a"),
    );
    await waitFor(() =>
      expect(mockPush).toHaveBeenCalledWith(buildWorkspaceUrl("ws_test"), {
        scroll: false,
      }),
    );
    expect(mockPush).not.toHaveBeenCalledWith(
      expect.stringContaining("/chat/anchor"),
      expect.anything(),
    );
    expect(clearMessages).toHaveBeenCalled();

    roadmapState.path = "/w/ws_test";
    rerender(
      <ChatContainer
        initialWorkspaceId="ws_test"
        initialChatId="chat-a"
        initialViewMode="chat"
      />,
    );
    expect(await screen.findByRole("heading", { name: "Drawing" })).toBeVisible();
  });

  it("hides roadmap creation and editing controls for read-only roadmap workspaces", async () => {
    const updateView = vi.fn();
    (roadmapState as unknown as { updateView: typeof updateView }).updateView = updateView;
    roadmapState.view = {
      ...curriculumFixture(),
      workspaceId: "ws_test",
      canWrite: false,
    };
    roadmapState.path = "/w/ws_test";
    render(<ChatContainer initialWorkspaceId="ws_test" />);

    expect(await screen.findByRole("heading", { name: "Drawing" })).toBeVisible();
    expect(screen.queryByRole("button", { name: "New Chat" })).not.toBeInTheDocument();
    expect(
      screen.queryByRole("button", { name: "Roadmap actions" }),
    ).not.toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "Topic context" })).not.toBeInTheDocument();
    expect(
      screen.queryByRole("button", { name: "Start learning" }),
    ).not.toBeInTheDocument();
    expect(
      screen.queryByRole("button", { name: "Continue learning" }),
    ).not.toBeInTheDocument();
    expect(apiFetchMock).not.toHaveBeenCalledWith(
      expect.stringContaining("/topics/"),
      expect.objectContaining({ method: "POST" }),
    );
    fireEvent.click(screen.getByRole("button", { name: "Switch to canvas" }));
    expect(mockPush).toHaveBeenCalledWith(buildCanvasUrl("ws_test", "anchor"));
    expect(screen.queryByRole("dialog")).not.toBeInTheDocument();
    delete (roadmapState as unknown as { updateView?: unknown }).updateView;
  });

  it("preserves ordinary workspace new-chat navigation without opening the roadmap composer", async () => {
    roadmapState.view = null;
    roadmapState.path = "/w/ws_test";
    render(<ChatContainer initialWorkspaceId="ws_test" />);

    const newChat = await screen.findByRole("button", { name: "New Chat" });
    expect(
      screen.queryByRole("button", { name: "Learning Roadmap" }),
    ).not.toBeInTheDocument();
    fireEvent.click(newChat);
    expect(mockPush).toHaveBeenCalledWith(buildWorkspaceUrl("ws_test"), {
      scroll: false,
    });
    expect(screen.queryByRole("dialog")).not.toBeInTheDocument();
  });

  it("surfaces an assistant persistence failure and recovers on retry save", async () => {
    roadmapState.view = { ...curriculumFixture(), workspaceId: "ws_test" };
    roadmapState.path = "/w/ws_test";
    let assistantSaves = 0;
    apiFetchMock.mockImplementation(async (_url: string, options?: RequestInit) => {
      const body = JSON.parse(String(options?.body ?? "{}"));
      if (body.role === "assistant") {
        assistantSaves += 1;
        if (assistantSaves === 1) throw new Error("Assistant save failed");
      }
      return {
        ...body,
        id: body.role === "user" ? "new-root" : body.id,
      };
    });
    vi.mocked(fetchGraphSnapshot).mockResolvedValueOnce({
      workspace,
      rootNodeId: "new-root",
      nodes: [
        {
          id: "new-root",
          workspaceId: "ws_test",
          parentId: null,
          role: "user",
          content: "Explain topic one",
          metadata: {},
          positionX: 0,
          positionY: 0,
          createdAt: "now",
          updatedAt: "now",
        },
      ],
      edges: [],
    } as never);
    const sendMessage = vi.fn(async (...args: unknown[]) => {
      const options = args[3] as
        | {
            onNodeCreated?: (info: {
              assistantNodeId: string;
              preparedUserMessage: boolean;
            }) => Promise<void>;
          }
        | undefined;
      await options?.onNodeCreated?.({
        assistantNodeId: "answer",
        preparedUserMessage: true,
      });
      return {
        assistantNodeId: "answer",
        content: "A useful answer",
        responseState: "completed" as const,
      };
    });
    mockUseChatStream.mockImplementation(() => ({
      ...defaultChatStreamState,
      tree: streamTreeForTest,
      sendMessage,
    }));

    render(<ChatContainer initialWorkspaceId="ws_test" />);
    fireEvent.click(await screen.findByRole("button", { name: "New Chat" }));
    fireEvent.change(screen.getByLabelText("Your first message"), {
      target: { value: "Explain topic one" },
    });
    fireEvent.click(screen.getByRole("button", { name: "Start chat" }));

    await waitFor(() => expect(sendMessage).toHaveBeenCalledTimes(1));
    expect(await screen.findByText("Response save failed")).toBeVisible();
    fireEvent.click(screen.getByRole("button", { name: "Retry save" }));

    await waitFor(() => expect(assistantSaves).toBe(2));
    await waitFor(() =>
      expect(screen.queryByText("Response save failed")).not.toBeInTheDocument(),
    );
  });

  it("initializes Socratic mode from persisted root metadata and persists toggles", async () => {
    const treeWithSocraticOff = {
      id: "tree_socratic",
      rootNodeId: "root_socratic",
      activeNodeId: "root_socratic",
      nodes: {
        root_socratic: {
          id: "root_socratic",
          parentId: null,
          childrenIds: [],
          role: "user" as const,
          content: "Explain indexes",
          createdAt: "2026-12-15T00:00:00.000Z",
          metadata: { socraticMode: false, title: "Indexes" },
        },
      },
      createdAt: "2026-12-15T00:00:00.000Z",
      updatedAt: "2026-12-15T00:00:00.000Z",
    };
    mockUseChatStream.mockReturnValue({
      ...defaultChatStreamState,
      tree: treeWithSocraticOff,
    });

    render(<ChatContainer initialWorkspaceId="ws_test" initialViewMode="chat" />);
    const toggle = await screen.findByRole("button", { name: "Socratic mode" });
    expect(toggle).toHaveAttribute("aria-pressed", "false");

    fireEvent.click(toggle);
    expect(toggle).toHaveAttribute("aria-pressed", "true");
    await waitFor(() =>
      expect(apiFetchMock).toHaveBeenCalledWith(
        "/workspaces/ws_test/nodes/root_socratic",
        expect.objectContaining({
          method: "PATCH",
          body: JSON.stringify({ metadata: { socraticMode: true } }),
        }),
      ),
    );
  });
});
