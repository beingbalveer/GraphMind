import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { ChatContainer } from "../ChatContainer";
import { curriculumFixture } from "@/components/roadmap/__tests__/fixtures";
import type { CurriculumView } from "@/lib/roadmapTypes";

const validateMock = vi.hoisted(() => vi.fn());
const openTopicSessionMock = vi.hoisted(() => vi.fn());
const readTopicBriefMock = vi.hoisted(() => vi.fn());
const listTopicSessionsMock = vi.hoisted(() => vi.fn());
const push = vi.hoisted(() => vi.fn());
const replace = vi.hoisted(() => vi.fn());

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
  loadTree: vi.fn(),
};
const mockUseChatStream = vi.fn(() => defaultChatStreamState);

vi.mock("@/hooks/useChatStream", () => ({
  useChatStream: () => mockUseChatStream(),
}));
vi.mock("next/navigation", () => ({
  usePathname: () => roadmapState.path,
  useRouter: () => ({ push, replace }),
  useSearchParams: () => new URLSearchParams(),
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
vi.mock("@/lib/roadmapApi", async (importOriginal) => {
  const actual = await importOriginal<typeof import("@/lib/roadmapApi")>();
  return {
    ...actual,
    validatePrerequisites: validateMock,
    openTopicSession: openTopicSessionMock,
    readTopicBrief: readTopicBriefMock,
    listTopicSessions: listTopicSessionsMock,
  };
});
const roadmapState = vi.hoisted(() => ({
  path: "/w/ws_test/chat/chat-a",
  view: null as CurriculumView | null,
  loading: false,
  error: null as Error | null,
}));
vi.mock("@/hooks/useRoadmap", () => ({
  useRoadmap: () => ({
    ...roadmapState,
    refresh: vi.fn(),
    updateProgress: vi.fn(),
    updateView: vi.fn(),
  }),
}));
vi.mock("@/components/roadmap/RoadmapCanvas", () => ({
  RoadmapCanvas: () => <div>Curriculum canvas</div>,
}));
vi.mock("@/components/canvas/GraphCanvas", () => ({
  GraphCanvas: () => <div>Conversation canvas</div>,
}));

beforeEach(() => {
  vi.clearAllMocks();
  roadmapState.path = "/w/ws_test/chat/chat-a";
  roadmapState.view = { ...curriculumFixture(), workspaceId: "ws_test" };
  roadmapState.loading = false;
  roadmapState.error = null;
  mockUseChatStream.mockReturnValue({ ...defaultChatStreamState });
});

describe("concept prerequisite validator in chat", () => {
  it("shows advisory guidance while sending the learner message and opens the prerequisite lesson", async () => {
    const sendMessage = vi.fn(async (..._args: unknown[]) => null);
    mockUseChatStream.mockReturnValue({
      ...defaultChatStreamState,
      sendMessage,
    });
    validateMock.mockResolvedValue({
      needsAttention: true,
      message: "To fully understand Simple forms, explore Line control first.",
      topicIds: ["topic2"],
      missingPrerequisites: [{ topicId: "topic1", title: "Line control" }],
    });
    openTopicSessionMock.mockResolvedValue({
      id: "lesson-prereq",
      chatId: "chat-prereq",
      topicId: "topic1",
      revisionId: "revision",
      isNew: true,
      lessonStartState: "pending",
      archived: false,
    });
    render(<ChatContainer initialWorkspaceId="ws_test" initialViewMode="chat" />);
    await screen.findByRole("heading", { name: "Test workspace" });

    const starter = await screen.findByRole("button", {
      name: /Explain LangGraph & State Machines/i,
    });
    fireEvent.click(starter);
    await waitFor(() => expect(sendMessage).toHaveBeenCalledTimes(1));
    await waitFor(() =>
      expect(validateMock).toHaveBeenCalledWith(
        "ws_test",
        expect.objectContaining({ prompt: expect.any(String) }),
      ),
    );
    const note = await screen.findByRole("note", {
      name: "Prerequisite guidance",
    });
    expect(note).toHaveTextContent("Line control");
    fireEvent.change(
      screen.getByPlaceholderText(
        "Message GraphMind, attach code or paste images...",
      ),
      { target: { value: "Still allowed to ask" } },
    );
    expect(screen.getByRole("button", { name: "Send message" })).toBeEnabled();
    fireEvent.click(
      screen.getByRole("button", { name: "Explore prerequisite Line control" }),
    );
    await waitFor(() =>
      expect(openTopicSessionMock).toHaveBeenCalledWith(
        "ws_test",
        "topic1",
        expect.any(String),
        false,
      ),
    );
    await waitFor(() =>
      expect(push).toHaveBeenCalledWith("/w/ws_test/chat/chat-prereq"),
    );
  });

  it("passes selected roadmap topic context and never blocks sending when validation fails", async () => {
    roadmapState.path = "/w/ws_test/chat/general-root";
    const root = {
      id: "general-root",
      role: "user" as const,
      content: "Explain advanced forms",
      parentId: null,
      childrenIds: [],
      metadata: { roadmapTopicIds: ["chosen"] },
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
    validateMock.mockRejectedValue(new Error("Validator unavailable"));
    render(
      <ChatContainer
        initialWorkspaceId="ws_test"
        initialChatId="general-root"
      />,
    );

    const input = await screen.findByPlaceholderText(
      "Message GraphMind, attach code or paste images...",
    );
    fireEvent.change(input, { target: { value: "A follow up in general chat" } });
    fireEvent.click(screen.getByRole("button", { name: "Send message" }));
    await waitFor(() => expect(sendMessage).toHaveBeenCalledTimes(1));
    await waitFor(() =>
      expect(validateMock).toHaveBeenCalledWith(
        "ws_test",
        expect.objectContaining({
          topicIds: ["chosen"],
          prompt: "A follow up in general chat",
        }),
      ),
    );
    fireEvent.change(input, { target: { value: "Another question" } });
    expect(screen.getByRole("button", { name: "Send message" })).toBeEnabled();
    expect(
      screen.queryByRole("note", { name: "Prerequisite guidance" }),
    ).not.toBeInTheDocument();
  });

  it("opens the prerequisite topic brief directly for read-only viewers", async () => {
    const view = { ...curriculumFixture(), workspaceId: "ws_test", canWrite: false };
    roadmapState.view = view;
    validateMock.mockResolvedValue({
      needsAttention: true,
      message: "To fully understand Simple forms, explore Line control first.",
      topicIds: ["topic2"],
      missingPrerequisites: [{ topicId: "topic1", title: "Line control" }],
    });
    const item = {
      ...view.candidate.items.find((candidate) => candidate.id === "topic1")!,
      title: "Line control",
    };
    readTopicBriefMock.mockResolvedValue({
      item,
      resources: [],
      prerequisites: [],
      progress: { topicId: "topic1", status: "not_started", completedAt: null },
      defaultChatId: null,
      latestCheck: null,
    });
    listTopicSessionsMock.mockResolvedValue({ sessions: [] });
    const sendMessage = vi.fn(async (..._args: unknown[]) => null);
    mockUseChatStream.mockReturnValue({
      ...defaultChatStreamState,
      sendMessage,
    });
    render(<ChatContainer initialWorkspaceId="ws_test" initialViewMode="chat" />);
    await screen.findByRole("heading", { name: "Test workspace" });

    const starter = await screen.findByRole("button", {
      name: /Explain LangGraph & State Machines/i,
    });
    fireEvent.click(starter);
    await screen.findByRole("note", {
      name: "Prerequisite guidance",
    });
    fireEvent.click(
      screen.getByRole("button", { name: "Explore prerequisite Line control" }),
    );
    await waitFor(() =>
      expect(readTopicBriefMock).toHaveBeenCalledWith(
        "ws_test",
        "topic1",
        expect.any(AbortSignal),
      ),
    );
    expect(push).not.toHaveBeenCalled();
    expect(openTopicSessionMock).not.toHaveBeenCalled();
    expect(
      await screen.findByRole("heading", { name: "Line control" }),
    ).toBeVisible();
  });

  it("clears stale guidance when a later validation request fails", async () => {
    const sendMessage = vi.fn(async (..._args: unknown[]) => null);
    mockUseChatStream.mockReturnValue({
      ...defaultChatStreamState,
      sendMessage,
    });
    validateMock
      .mockResolvedValueOnce({
        needsAttention: true,
        message: "To fully understand Simple forms, explore Line control first.",
        topicIds: ["topic2"],
        missingPrerequisites: [{ topicId: "topic1", title: "Line control" }],
      })
      .mockRejectedValueOnce(new Error("Validator unavailable"));
    render(<ChatContainer initialWorkspaceId="ws_test" initialViewMode="chat" />);
    await screen.findByRole("heading", { name: "Test workspace" });
    const starter = await screen.findByRole("button", {
      name: /Explain LangGraph & State Machines/i,
    });
    fireEvent.click(starter);
    expect(
      await screen.findByRole("note", { name: "Prerequisite guidance" }),
    ).toBeVisible();
    const input = screen.getByPlaceholderText(
      "Message GraphMind, attach code or paste images...",
    );
    fireEvent.change(input, { target: { value: "Another question" } });
    fireEvent.click(screen.getByRole("button", { name: "Send message" }));
    await waitFor(() =>
      expect(
        screen.queryByRole("note", { name: "Prerequisite guidance" }),
      ).not.toBeInTheDocument(),
    );
    fireEvent.change(input, { target: { value: "Still allowed to ask" } });
    expect(screen.getByRole("button", { name: "Send message" })).toBeEnabled();
  });

  it("clears guidance when a later turn has no missing prerequisites", async () => {
    const sendMessage = vi.fn(async (..._args: unknown[]) => null);
    mockUseChatStream.mockReturnValue({
      ...defaultChatStreamState,
      sendMessage,
    });
    validateMock
      .mockResolvedValueOnce({
        needsAttention: true,
        message: "To fully understand Simple forms, explore Line control first.",
        topicIds: ["topic2"],
        missingPrerequisites: [{ topicId: "topic1", title: "Line control" }],
      })
      .mockResolvedValueOnce({
        needsAttention: false,
        message: "",
        topicIds: [],
        missingPrerequisites: [],
      });
    render(<ChatContainer initialWorkspaceId="ws_test" initialViewMode="chat" />);
    await screen.findByRole("heading", { name: "Test workspace" });
    const starter = await screen.findByRole("button", {
      name: /Explain LangGraph & State Machines/i,
    });
    fireEvent.click(starter);
    expect(
      await screen.findByRole("note", { name: "Prerequisite guidance" }),
    ).toBeVisible();
    const input = screen.getByPlaceholderText(
      "Message GraphMind, attach code or paste images...",
    );
    fireEvent.change(input, { target: { value: "Tell me a joke" } });
    fireEvent.click(screen.getByRole("button", { name: "Send message" }));
    await waitFor(() =>
      expect(
        screen.queryByRole("note", { name: "Prerequisite guidance" }),
      ).not.toBeInTheDocument(),
    );
  });
});
