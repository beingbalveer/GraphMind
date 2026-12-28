import { readFileSync } from "node:fs";
import path from "node:path";
import { fireEvent, render, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it, vi } from "vitest";

import { ChatSidebar } from "../ChatSidebar";
import type { ChatItem } from "@/lib/workspaceApi";

// Mock AuthContext for UserMenu
vi.mock("@/context/AuthContext", () => ({
  useAuth: () => ({
    user: { id: "u-1", email: "tester@graphmind.app", fullName: "Test User", provider: "google" },
    logout: vi.fn(),
  }),
}));

const mockChats: ChatItem[] = [
  {
    id: "chat-1",
    workspaceId: "ws-1",
    title: "Quantum Computing Exploration",
    createdAt: new Date().toISOString(),
    updatedAt: new Date().toISOString(),
    nodeCount: 2,
    pinned: false,
  },
  {
    id: "chat-2",
    workspaceId: "ws-1",
    title: "Pinned Architecture Notes",
    createdAt: new Date().toISOString(),
    updatedAt: new Date().toISOString(),
    nodeCount: 5,
    pinned: true,
  },
];

describe("ChatSidebar & UserMenu Contract (Scope 3, Task 2)", () => {
  it("enforces zero raw <button> elements and semantic tokens in ChatSidebar and UserMenu", () => {
    const files = ["ChatSidebar.tsx", "../layout/UserMenu.tsx"];

    for (const relPath of files) {
      const content = readFileSync(
        path.resolve(process.cwd(), `src/components/chat/${relPath}`),
        "utf8"
      );

      // No raw <button> tags
      expect(content, `${relPath} must not contain raw <button> elements`).not.toMatch(/<button\b/);

      // No hardcoded zinc or white utility classes
      expect(
        content,
        `${relPath} must not contain hardcoded zinc or white utility classes`
      ).not.toMatch(/\b(?:bg|text|border|ring)-(?:white|zinc)-/);
    }
  });

  it("renders thread groups, shows active chat with aria-current, and handles chat selection", async () => {
    const user = userEvent.setup();
    const handleSelectChat = vi.fn();
    const handleToggle = vi.fn();
    const handleNewChat = vi.fn();
    const handleRename = vi.fn().mockResolvedValue(undefined);
    const handleDelete = vi.fn();

    render(
      <ChatSidebar
        isOpen={true}
        onToggle={handleToggle}
        chats={mockChats}
        activeChatId="chat-1"
        onSelectChat={handleSelectChat}
        onDeleteChat={handleDelete}
        onRenameChat={handleRename}
        onNewChat={handleNewChat}
        workspaceName="Research Lab"
      />
    );

    // Workspace name displayed
    expect(screen.getByText("Research Lab")).toBeInTheDocument();

    // Both chats should be rendered
    const activeChatEl = screen.getByText("Quantum Computing Exploration").closest("[role='button']");
    const pinnedChatEl = screen.getByText("Pinned Architecture Notes").closest("[role='button']");

    expect(activeChatEl).toBeInTheDocument();
    expect(pinnedChatEl).toBeInTheDocument();

    // Active chat has aria-current="page"
    expect(activeChatEl).toHaveAttribute("aria-current", "page");
    expect(pinnedChatEl).not.toHaveAttribute("aria-current");

    // Clicking chat item invokes onSelectChat
    if (pinnedChatEl) {
      await user.click(pinnedChatEl);
      expect(handleSelectChat).toHaveBeenCalledWith(mockChats[1]);
    }

    // Keyboard selection via Enter key
    if (activeChatEl) {
      handleSelectChat.mockClear();
      (activeChatEl as HTMLElement).focus();
      await user.keyboard("{Enter}");
      expect(handleSelectChat).toHaveBeenCalledWith(mockChats[0]);
    }
  });

  it("triggers actions for new chat and toggle button", async () => {
    const user = userEvent.setup();
    const handleToggle = vi.fn();
    const handleNewChat = vi.fn();
    const handleOpenFileLibrary = vi.fn();
    const handleOpenSettings = vi.fn();

    render(
      <ChatSidebar
        isOpen={true}
        onToggle={handleToggle}
        chats={mockChats}
        activeChatId={null}
        onSelectChat={vi.fn()}
        onDeleteChat={vi.fn()}
        onRenameChat={vi.fn().mockResolvedValue(undefined)}
        onNewChat={handleNewChat}
        onOpenFileLibrary={handleOpenFileLibrary}
        onOpenSettings={handleOpenSettings}
      />
    );

    const newChatBtn = screen.getByRole("button", { name: /new chat/i });
    await user.click(newChatBtn);
    expect(handleNewChat).toHaveBeenCalledTimes(1);

    const toggleBtn = screen.getByRole("button", { name: /collapse sidebar/i });
    await user.click(toggleBtn);
    expect(handleToggle).toHaveBeenCalledTimes(1);

    const fileLibraryBtn = screen.getByRole("button", { name: /workspace file library/i });
    await user.click(fileLibraryBtn);
    expect(handleOpenFileLibrary).toHaveBeenCalledTimes(1);

    expect(screen.queryByRole("button", { name: /^settings$/i })).not.toBeInTheDocument();

    const userMenuBtn = screen.getByRole("button", { name: /user profile menu/i });
    await user.click(userMenuBtn);

    const settingsBtn = screen.getByRole("menuitem", { name: /settings/i });
    await user.click(settingsBtn);
    expect(handleOpenSettings).toHaveBeenCalledTimes(1);
  });

  it("renders a Mobile Review navigation action wired to the workspace route", async () => {
    const user = userEvent.setup();
    const handleOpenMobileReview = vi.fn();

    render(
      <ChatSidebar
        isOpen={true}
        onToggle={vi.fn()}
        chats={mockChats}
        activeChatId="chat-1"
        onSelectChat={vi.fn()}
        onDeleteChat={vi.fn()}
        onRenameChat={vi.fn().mockResolvedValue(undefined)}
        onOpenMobileReview={handleOpenMobileReview}
      />
    );

    const mobileReviewBtn = screen.getByRole("button", { name: "Mobile Review" });
    await user.click(mobileReviewBtn);
    expect(handleOpenMobileReview).toHaveBeenCalledTimes(1);
  });

  it("marks File Library as active and unhighlights chats when isLibraryActive is true", () => {
    render(
      <ChatSidebar
        isOpen={true}
        onToggle={vi.fn()}
        chats={mockChats}
        activeChatId="chat-1"
        isLibraryActive={true}
        onSelectChat={vi.fn()}
        onDeleteChat={vi.fn()}
        onRenameChat={vi.fn().mockResolvedValue(undefined)}
        onOpenFileLibrary={vi.fn()}
      />
    );

    const fileLibraryBtn = screen.getByRole("button", { name: /workspace file library/i });
    expect(fileLibraryBtn).toHaveAttribute("aria-current", "page");
    expect(fileLibraryBtn).toHaveClass("bg-surface-hover", "text-foreground", "font-medium");

    // Chat 1 is NOT active when library is active
    const chatEl = screen.getByText("Quantum Computing Exploration").closest("[role='button']");
    expect(chatEl).not.toHaveAttribute("aria-current");
  });

  it("renders Learning Roadmap action and marks it active when the roadmap screen is open", () => {
    const handleOpenRoadmap = vi.fn();
    render(
      <ChatSidebar
        isOpen={true}
        onToggle={vi.fn()}
        chats={mockChats}
        activeChatId="chat-1"
        onSelectChat={vi.fn()}
        onDeleteChat={vi.fn()}
        onRenameChat={vi.fn().mockResolvedValue(undefined)}
        onOpenRoadmap={handleOpenRoadmap}
        isRoadmapActive={false}
      />
    );

    const roadmapBtn = screen.getByRole("button", { name: /learning roadmap/i });
    expect(roadmapBtn).toBeInTheDocument();
    expect(roadmapBtn).not.toHaveAttribute("aria-current");
  });

  it("marks Learning Roadmap as active when the roadmap screen is open", () => {
    render(
      <ChatSidebar
        isOpen={true}
        onToggle={vi.fn()}
        chats={mockChats}
        activeChatId="chat-1"
        isRoadmapActive={true}
        onOpenRoadmap={vi.fn()}
        onSelectChat={vi.fn()}
        onDeleteChat={vi.fn()}
        onRenameChat={vi.fn().mockResolvedValue(undefined)}
      />
    );

    const roadmapBtn = screen.getByRole("button", { name: /learning roadmap/i });
    expect(roadmapBtn).toHaveAttribute("aria-current", "page");
  });

  it("opens Learning Stats from the sidebar and marks it active without highlighting chats", async () => {
    const user = userEvent.setup();
    const handleOpenLearningStats = vi.fn();
    const { rerender } = render(
      <ChatSidebar
        isOpen={true}
        onToggle={vi.fn()}
        chats={mockChats}
        activeChatId="chat-1"
        onSelectChat={vi.fn()}
        onDeleteChat={vi.fn()}
        onRenameChat={vi.fn().mockResolvedValue(undefined)}
        onOpenLearningStats={handleOpenLearningStats}
        isStatsActive={false}
      />
    );

    const statsBtn = screen.getByRole("button", { name: /learning stats/i });
    expect(statsBtn).not.toHaveAttribute("aria-current");
    await user.click(statsBtn);
    expect(handleOpenLearningStats).toHaveBeenCalledOnce();

    rerender(
      <ChatSidebar
        isOpen={true}
        onToggle={vi.fn()}
        chats={mockChats}
        activeChatId="chat-1"
        onSelectChat={vi.fn()}
        onDeleteChat={vi.fn()}
        onRenameChat={vi.fn().mockResolvedValue(undefined)}
        onOpenLearningStats={handleOpenLearningStats}
        isStatsActive={true}
      />
    );
    expect(screen.getByRole("button", { name: /learning stats/i })).toHaveAttribute(
      "aria-current",
      "page",
    );
    const chatEl = screen
      .getByText("Quantum Computing Exploration")
      .closest("[role='button']");
    expect(chatEl).not.toHaveAttribute("aria-current");
  });

  it("renders a flat conversation list with a small serif heading and pinned chat on top", () => {
    render(
      <ChatSidebar
        isOpen={true}
        onToggle={vi.fn()}
        chats={mockChats}
        activeChatId="chat-1"
        onSelectChat={vi.fn()}
        onDeleteChat={vi.fn()}
        onRenameChat={vi.fn().mockResolvedValue(undefined)}
      />
    );

    const conversationsHeader = screen.getByRole("heading", { name: "Conversations" });
    expect(conversationsHeader).toBeInTheDocument();
    expect(conversationsHeader).toHaveClass("text-xs", "font-roadmap-display", "text-foreground-muted");
    expect(screen.queryByText("General conversations")).not.toBeInTheDocument();
    expect(screen.queryByText("Topic conversations")).not.toBeInTheDocument();

    // Date-based split section headers are gone
    expect(screen.queryByText("Pinned")).not.toBeInTheDocument();
    expect(screen.queryByText("Today")).not.toBeInTheDocument();
    expect(screen.queryByText("Earlier")).not.toBeInTheDocument();

    // Pin icon on pinned chat
    const pinIcon = screen.getByLabelText("Pinned");
    expect(pinIcon).toBeInTheDocument();

    // Pinned chat appears before unpinned chat
    const chatElements = screen.getAllByRole("button").filter((el) =>
      el.textContent?.includes("Computing") || el.textContent?.includes("Architecture")
    );
    expect(chatElements[0]).toHaveTextContent("Pinned Architecture Notes");
    expect(chatElements[1]).toHaveTextContent("Quantum Computing Exploration");
  });

  it("shows topic-associated chats in the same flat list without topic headers", () => {
    const topicChat: ChatItem = {
      ...mockChats[0],
      id: "lesson-1",
      title: "My lesson session",
      topicAssociation: {
        sessionId: "session-1",
        topicId: "topic-1",
        title: "Vector databases",
        archived: false,
      },
    };
    render(
      <ChatSidebar
        isOpen
        onToggle={vi.fn()}
        chats={[...mockChats, topicChat]}
        activeChatId="lesson-1"
        onSelectChat={vi.fn()}
        onDeleteChat={vi.fn()}
        onRenameChat={vi.fn().mockResolvedValue(undefined)}
      />,
    );
    const conversations = screen.getByRole("region", { name: "Conversations" });
    expect(conversations).toBeInTheDocument();
    expect(within(conversations).getByText("My lesson session")).toBeInTheDocument();
    expect(within(conversations).getByText("Pinned Architecture Notes")).toBeInTheDocument();
    expect(within(conversations).getByText("Quantum Computing Exploration")).toBeInTheDocument();
    expect(screen.queryByText("Vector databases")).not.toBeInTheDocument();
    expect(screen.queryByRole("region", { name: "Topic conversations" })).not.toBeInTheDocument();
  });

  it("supports keyboard selection with Space and keeps nested chat option menus from selecting the row", async () => {
    const user = userEvent.setup({ pointerEventsCheck: 0 });
    const handleSelectChat = vi.fn();
    const handleTogglePinChat = vi.fn().mockResolvedValue(undefined);

    render(
      <ChatSidebar
        isOpen={true}
        onToggle={vi.fn()}
        chats={mockChats}
        activeChatId="chat-1"
        onSelectChat={handleSelectChat}
        onDeleteChat={vi.fn()}
        onRenameChat={vi.fn().mockResolvedValue(undefined)}
        onTogglePinChat={handleTogglePinChat}
      />,
    );

    const activeChatEl = screen
      .getByText("Quantum Computing Exploration")
      .closest("[role='button']") as HTMLElement;
    activeChatEl.focus();
    await user.keyboard(" ");
    expect(handleSelectChat).toHaveBeenCalledWith(mockChats[0]);

    handleSelectChat.mockClear();
    const optionsButton = within(activeChatEl).getByRole("button", {
      name: "More options",
    });
    optionsButton.focus();
    await user.keyboard("{Enter}");

    expect(screen.getByRole("menu")).toBeVisible();
    expect(handleSelectChat).not.toHaveBeenCalled();

    await user.keyboard("{Escape}");
    expect(screen.queryByRole("menu")).not.toBeInTheDocument();
    expect(optionsButton).toHaveFocus();
    expect(handleSelectChat).not.toHaveBeenCalled();

    await user.keyboard("{ArrowDown}");
    await user.keyboard("{Enter}");
    expect(handleTogglePinChat).toHaveBeenCalledWith("chat-1", true);
    expect(handleSelectChat).not.toHaveBeenCalled();
  }, 30000);

  it("exposes the mobile backdrop and collapsed sidebar rail with semantic structure", () => {
    const handleToggle = vi.fn();
    const { container, rerender } = render(
      <ChatSidebar
        isOpen={true}
        onToggle={handleToggle}
        chats={mockChats}
        activeChatId="chat-1"
        onSelectChat={vi.fn()}
        onDeleteChat={vi.fn()}
        onRenameChat={vi.fn().mockResolvedValue(undefined)}
      />,
    );

    const backdrop = container.querySelector(".bg-overlay");
    expect(backdrop).not.toBeNull();
    expect(backdrop).toHaveClass("fixed", "inset-0", "z-30", "md:hidden");
    fireEvent.click(backdrop!);
    expect(handleToggle).toHaveBeenCalledTimes(1);

    const aside = container.querySelector("aside");
    expect(aside).toHaveClass(
      "fixed",
      "md:relative",
      "max-w-[calc(100vw-3rem)]",
      "md:max-w-none",
      "bg-navigation",
    );
    expect(screen.getByRole("button", { name: "Collapse sidebar" })).toBeVisible();

    rerender(
      <ChatSidebar
        isOpen={false}
        onToggle={handleToggle}
        chats={mockChats}
        activeChatId="chat-1"
        onSelectChat={vi.fn()}
        onDeleteChat={vi.fn()}
        onRenameChat={vi.fn().mockResolvedValue(undefined)}
      />,
    );

    expect(container.querySelector(".bg-overlay")).toBeNull();
    expect(screen.getByRole("button", { name: "Expand sidebar" })).toBeVisible();
    expect(screen.getByRole("button", { name: "Threads (2)" })).toBeVisible();
    expect(
      screen.getByRole("heading", { name: "Conversations" }).closest(".hidden"),
    ).not.toBeNull();
    expect(container.querySelector("aside")).toHaveStyle({ width: "56px" });
  });
});
