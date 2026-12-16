import React from "react";
import { render, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { beforeEach, describe, expect, it, vi } from "vitest";
import type { ConversationTree } from "@graphmind/shared";

vi.mock("@/lib/quizApi", async (importOriginal) => {
  const actual = await importOriginal<typeof import("@/lib/quizApi")>();
  return {
    ...actual,
    generateQuickQuiz: vi.fn(),
    getQuickQuiz: vi.fn(),
    submitQuickQuiz: vi.fn(),
  };
});

import * as quizApi from "@/lib/quizApi";
import { ChatMessage } from "@/components/chat/ChatMessage";
import { SidePeekBranchSheet } from "@/components/chat/SidePeekBranchSheet";

const assistantNode = {
  id: "assistant-quiz-1",
  parentId: "user-1",
  childrenIds: [],
  role: "assistant" as const,
  content: "PostgreSQL uses Write-Ahead Logging for durability and crash recovery.",
  createdAt: "2026-12-15T00:01:00.000Z",
};

const quizSession: quizApi.QuizSession = {
  id: "quiz-int-1",
  workspaceId: "ws-1",
  nodeId: assistantNode.id,
  concept: "PostgreSQL Durability",
  status: "in_progress",
  totalQuestions: 3,
  correctCount: 0,
  score: 0,
  createdAt: "2026-12-15T00:00:00.000Z",
  updatedAt: "2026-12-15T00:00:00.000Z",
  completedAt: null,
  questions: [
    {
      id: "q1",
      format: "multiple_choice",
      question: "What does PostgreSQL use for durability?",
      options: [
        { id: "A", text: "Write-Ahead Logging" },
        { id: "B", text: "Local storage" },
      ],
    },
  ],
};

const tree: ConversationTree = {
  id: "tree-1",
  createdAt: "2026-12-15T00:00:00.000Z",
  updatedAt: "2026-12-15T00:00:00.000Z",
  rootNodeId: "user-1",
  activeNodeId: assistantNode.id,
  nodes: {
    "user-1": {
      id: "user-1",
      parentId: null,
      childrenIds: [assistantNode.id],
      role: "user",
      content: "How does PostgreSQL guarantee durability?",
      createdAt: "2026-12-15T00:00:00.000Z",
    },
    [assistantNode.id]: {
      ...assistantNode,
    },
  },
};

describe("Quick quiz entry points", () => {
  beforeEach(() => {
    vi.clearAllMocks();
    vi.mocked(quizApi.generateQuickQuiz).mockResolvedValue(quizSession);
  });

  it("offers Quiz me on this from the assistant learning actions and opens the surface", async () => {
    const user = userEvent.setup();
    render(
      <ChatMessage
        message={assistantNode}
        workspaceId="ws-1"
        isLastAssistantMessage
        onLearningAction={vi.fn()}
      />
    );

    const button = screen.getByRole("button", { name: "Quiz me on this" });
    expect(button).toBeVisible();
    await user.click(button);

    const dialog = await screen.findByRole("dialog", { name: "Quick quiz" });
    expect(
      await within(dialog).findByText("What does PostgreSQL use for durability?")
    ).toBeVisible();
    expect(quizApi.generateQuickQuiz).toHaveBeenCalledWith(
      "ws-1",
      expect.objectContaining({ nodeId: assistantNode.id, count: 4 })
    );
  });

  it("offers Quiz me on this on earlier assistant messages via the action row", async () => {
    const user = userEvent.setup();
    render(
      <ChatMessage
        message={assistantNode}
        workspaceId="ws-1"
        isLastAssistantMessage={false}
        onLearningAction={vi.fn()}
      />
    );

    const trigger = screen.getByTestId(`quick-quiz-trigger-${assistantNode.id}`);
    expect(trigger).toBeVisible();
    await user.click(trigger);
    expect(
      await screen.findByText("What does PostgreSQL use for durability?")
    ).toBeVisible();
  });

  it("exposes Quiz me on this inside the canvas side-peek branch sheet", async () => {
    const user = userEvent.setup();
    render(
      <SidePeekBranchSheet
        isOpen
        tree={tree}
        workspaceId="ws-1"
        historyStack={[{ nodeId: assistantNode.id, excerpt: "Durability" }]}
        historyIndex={0}
        onClose={vi.fn()}
        onNavigateBack={vi.fn()}
        onNavigateForward={vi.fn()}
        onPushBranch={vi.fn()}
        onPromoteToPrimary={vi.fn()}
        onSendMessage={vi.fn()}
      />
    );

    const trigger = screen.getByTestId(`quick-quiz-trigger-${assistantNode.id}`);
    expect(trigger).toBeVisible();
    await user.click(trigger);
    const dialog = await screen.findByRole("dialog", { name: "Quick quiz" });
    expect(
      await within(dialog).findByText("What does PostgreSQL use for durability?")
    ).toBeVisible();
  });
});
