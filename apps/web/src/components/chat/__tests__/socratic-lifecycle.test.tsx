import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";

const streamMock = vi.hoisted(() => ({
  tree: null as unknown,
  activeMessages: [] as unknown[],
}));
const sendMessageMock = vi.hoisted(() => vi.fn());
const updateNodeMetadataMock = vi.hoisted(() => vi.fn());
const apiFetchMock = vi.hoisted(() => vi.fn());
const preferencesState = vi.hoisted(() => ({
  tutorStyle: "socratic" as "socratic" | "concise" | "detailed",
}));
const roadmapState = vi.hoisted(() => ({
  path: "/w/ws_test",
  search: "",
  view: null as unknown,
  loading: false,
  error: null as unknown,
}));

vi.mock("@/hooks/useChatStream", () => ({
  isRetryableAssistantResponse: () => false,
  useChatStream: () => ({
    tree: streamMock.tree,
    activeMessages: streamMock.activeMessages,
    isStreaming: false,
    streamingNodeId: null,
    error: null,
    activeBranch: null,
    setBranchContext: vi.fn(),
    clearBranchContext: vi.fn(),
    switchBranch: vi.fn(),
    clearError: vi.fn(),
    sendMessage: sendMessageMock,
    retryLastMessage: vi.fn(),
    regenerateResponse: vi.fn(),
    editUserMessage: vi.fn(),
    stopStreaming: vi.fn(),
    clearMessages: vi.fn(),
    deleteBranch: vi.fn(),
    updateNodeMetadata: updateNodeMetadataMock,
    loadTree: vi.fn(),
  }),
}));

vi.mock("next/navigation", () => ({
  usePathname: () => roadmapState.path,
  useRouter: () => ({ push: vi.fn(), replace: vi.fn() }),
  useSearchParams: () => new URLSearchParams(roadmapState.search),
}));

vi.mock("@/context/AuthContext", () => ({
  useAuth: () => ({ logout: vi.fn(), user: null }),
}));

vi.mock("@/context/PreferencesContext", () => ({
  usePreferences: () => ({
    preferences: {
      theme: "system",
      readingFontSize: "md",
      reducedMotion: false,
      defaultStudyHours: 4,
      tutorStyle: preferencesState.tutorStyle,
      version: 1,
      updatedAt: "",
    },
    save: vi.fn(),
    isAuthenticated: false,
    isLoading: false,
    error: null,
    reload: vi.fn(),
  }),
}));

vi.mock("@/lib/workspaceApi", async (importOriginal) => {
  const actual = await importOriginal<typeof import("@/lib/workspaceApi")>();
  return {
    ...actual,
    fetchWorkspace: vi.fn(async () => ({
      id: "ws_test",
      name: "Test workspace",
    })),
    fetchGraphSnapshot: vi.fn(async () => null),
    fetchWorkspaceChats: vi.fn(async () => []),
    deleteWorkspaceChat: vi.fn(async () => true),
  };
});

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

vi.mock("@/hooks/useRoadmap", () => ({
  useRoadmap: () => ({
    ...roadmapState,
    refresh: vi.fn(),
    updateProgress: vi.fn(),
  }),
}));

vi.mock("@/components/canvas/GraphCanvas", () => ({
  GraphCanvas: () => <div>Conversation canvas</div>,
}));

import { ChatContainer } from "../ChatContainer";

const PROMPT_PLACEHOLDER =
  "Message GraphMind, attach code or paste images...";

function makeRoot(id: string, metadata: Record<string, unknown> = {}) {
  return {
    id,
    parentId: null,
    childrenIds: [] as string[],
    role: "user" as const,
    content: "Explain database indexes",
    createdAt: "2026-12-15T00:00:00.000Z",
    metadata,
  };
}

function makeTree(id: string, metadata: Record<string, unknown> = {}) {
  const root = makeRoot(id, metadata);
  return {
    id: `tree-${id}`,
    rootNodeId: id,
    activeNodeId: id,
    nodes: { [id]: root },
    createdAt: "2026-12-15T00:00:00.000Z",
    updatedAt: "2026-12-15T00:00:00.000Z",
  };
}

function sendPrompt(prompt: string) {
  const input = screen.getByPlaceholderText(PROMPT_PLACEHOLDER);
  fireEvent.change(input, { target: { value: prompt } });
  fireEvent.click(screen.getByRole("button", { name: "Send message" }));
}

describe("Socratic mode conversation lifecycle", () => {
  beforeEach(() => {
    vi.clearAllMocks();
    streamMock.tree = null;
    streamMock.activeMessages = [];
    sendMessageMock.mockResolvedValue(null);
    apiFetchMock.mockResolvedValue({});
    preferencesState.tutorStyle = "socratic";
    roadmapState.path = "/w/ws_test";
    roadmapState.search = "";
    roadmapState.view = null;
    roadmapState.loading = false;
    roadmapState.error = null;
  });

  it("keeps an explicit OFF toggle through first-message root creation (preference: socratic)", async () => {
    const { rerender } = render(
      <ChatContainer initialWorkspaceId="ws_test" initialViewMode="chat" />,
    );

    const toggle = await screen.findByRole("button", { name: "Socratic mode" });
    expect(toggle).toHaveAttribute("aria-pressed", "true");
    fireEvent.click(toggle);
    expect(toggle).toHaveAttribute("aria-pressed", "false");

    sendPrompt("First prompt");
    await waitFor(() => expect(sendMessageMock).toHaveBeenCalledTimes(1));
    expect(sendMessageMock.mock.calls[0][3]).toMatchObject({
      socraticMode: false,
      tutorStyle: "socratic",
    });

    streamMock.tree = makeTree("root-off", {});
    rerender(
      <ChatContainer initialWorkspaceId="ws_test" initialViewMode="chat" />,
    );
    expect(screen.getByRole("button", { name: "Socratic mode" })).toHaveAttribute(
      "aria-pressed",
      "false",
    );

    sendPrompt("Second prompt");
    await waitFor(() => expect(sendMessageMock).toHaveBeenCalledTimes(2));
    expect(sendMessageMock.mock.calls[1][3]).toMatchObject({
      socraticMode: false,
    });
  });

  it("keeps an explicit ON toggle through first-message root creation (preference: concise)", async () => {
    preferencesState.tutorStyle = "concise";
    const { rerender } = render(
      <ChatContainer initialWorkspaceId="ws_test" initialViewMode="chat" />,
    );

    const toggle = await screen.findByRole("button", { name: "Socratic mode" });
    expect(toggle).toHaveAttribute("aria-pressed", "false");
    fireEvent.click(toggle);
    expect(toggle).toHaveAttribute("aria-pressed", "true");

    sendPrompt("First prompt");
    await waitFor(() => expect(sendMessageMock).toHaveBeenCalledTimes(1));
    expect(sendMessageMock.mock.calls[0][3]).toMatchObject({
      socraticMode: true,
      tutorStyle: "concise",
    });

    streamMock.tree = makeTree("root-on", {});
    rerender(
      <ChatContainer initialWorkspaceId="ws_test" initialViewMode="chat" />,
    );
    expect(screen.getByRole("button", { name: "Socratic mode" })).toHaveAttribute(
      "aria-pressed",
      "true",
    );

    sendPrompt("Second prompt");
    await waitFor(() => expect(sendMessageMock).toHaveBeenCalledTimes(2));
    expect(sendMessageMock.mock.calls[1][3]).toMatchObject({
      socraticMode: true,
    });
  });

  it("forwards the persisted conversation mode when resuming a saved root", async () => {
    roadmapState.path = "/w/ws_test/chat/root-resume";
    const root = makeRoot("root-resume", { socraticMode: true });
    streamMock.tree = {
      ...makeTree("root-resume", { socraticMode: true }),
      nodes: { "root-resume": root },
    };
    streamMock.activeMessages = [root];

    render(
      <ChatContainer
        initialWorkspaceId="ws_test"
        initialChatId="root-resume"
        initialViewMode="chat"
      />,
    );

    await screen.findByText("Test workspace", { selector: "span" });
    fireEvent.click(await screen.findByRole("button", { name: "Resume response" }));
    await waitFor(() => expect(sendMessageMock).toHaveBeenCalledTimes(1));
    expect(sendMessageMock.mock.calls[0][3]).toMatchObject({
      preparedUserMessageId: "root-resume",
      socraticMode: true,
      tutorStyle: "socratic",
    });
  });

  it("forwards the persisted conversation mode on branch replies", async () => {
    roadmapState.path = "/w/ws_test/chat/root-branch";
    const root = makeRoot("root-branch", { socraticMode: true });
    root.childrenIds = ["assistant-branch"];
    const assistant = {
      id: "assistant-branch",
      parentId: "root-branch",
      childrenIds: [],
      role: "assistant" as const,
      content: "Indexes speed up lookups at the cost of writes.",
      createdAt: "2026-12-15T00:00:01.000Z",
      metadata: {},
    };
    streamMock.tree = {
      ...makeTree("root-branch", { socraticMode: true }),
      activeNodeId: "assistant-branch",
      nodes: {
        "root-branch": root,
        "assistant-branch": assistant,
      },
    };
    streamMock.activeMessages = [root, assistant];

    render(
      <ChatContainer
        initialWorkspaceId="ws_test"
        initialChatId="root-branch"
        initialViewMode="chat"
      />,
    );

    await screen.findByText("Test workspace", { selector: "span" });
    fireEvent.click(await screen.findByRole("button", { name: "Explain simply" }));
    await waitFor(() => expect(sendMessageMock).toHaveBeenCalledTimes(1));
    expect(sendMessageMock.mock.calls[0][3]).toMatchObject({
      branchOverride: { parentNodeId: "assistant-branch" },
      socraticMode: true,
      tutorStyle: "socratic",
    });
  });

  it("updates local node metadata and surfaces a failed persistence PATCH", async () => {
    roadmapState.path = "/w/ws_test/chat/root-patch";
    streamMock.tree = makeTree("root-patch", { socraticMode: false });
    apiFetchMock.mockRejectedValue(new Error("offline"));

    render(
      <ChatContainer
        initialWorkspaceId="ws_test"
        initialChatId="root-patch"
        initialViewMode="chat"
      />,
    );

    await screen.findByText("Test workspace", { selector: "span" });
    const toggle = await screen.findByRole("button", { name: "Socratic mode" });
    expect(toggle).toHaveAttribute("aria-pressed", "false");
    fireEvent.click(toggle);
    expect(updateNodeMetadataMock).toHaveBeenCalledWith("root-patch", {
      socraticMode: true,
    });

    await waitFor(() =>
      expect(apiFetchMock).toHaveBeenCalledWith(
        "/workspaces/ws_test/nodes/root-patch",
        expect.objectContaining({ method: "PATCH" }),
      ),
    );
    await waitFor(() =>
      expect(updateNodeMetadataMock).toHaveBeenCalledWith("root-patch", {
        socraticMode: false,
      }),
    );
    await waitFor(() =>
      expect(screen.getByRole("alert")).toHaveTextContent(
        "Could not save Socratic mode. Try again.",
      ),
    );
    expect(screen.getByRole("button", { name: "Socratic mode" })).toHaveAttribute(
      "aria-pressed",
      "false",
    );
  });
});
