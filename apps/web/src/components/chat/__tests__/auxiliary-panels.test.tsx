import React from "react";
import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it, vi } from "vitest";

import { QuizCard } from "../QuizCard";
import { SidePeekBranchSheet } from "../SidePeekBranchSheet";
import { ConversationTree } from "@graphmind/shared";

describe("Auxiliary Panels & Repeated Patterns", () => {
  const mockTree: ConversationTree = {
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
        content: "What is attention mechanism?",
        createdAt: "2026-09-10T00:00:00.000Z",
      },
      "node-1": {
        id: "node-1",
        parentId: "root-1",
        childrenIds: ["node-2"],
        role: "assistant",
        content: "Attention allows models to focus on relevant tokens.",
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

  it("renders QuizCard with interactive options and semantic badges", async () => {
    const user = userEvent.setup();
    const quizJson = JSON.stringify({
      concept: "Attention",
      question: "Which component computes similarity in self-attention?",
      options: [
        { id: "A", text: "Dot product of Query and Key", isCorrect: true },
        { id: "B", text: "Linear feed-forward layer", isCorrect: false },
      ],
      explanation: "Self-attention computes dot products between queries and keys.",
    });

    render(<QuizCard rawCode={quizJson} />);

    // Renders interactive quiz header and question
    expect(screen.getByText("Interactive Quiz")).toBeInTheDocument();
    expect(screen.getByText("Attention")).toBeInTheDocument();
    expect(screen.getByText("Which component computes similarity in self-attention?")).toBeInTheDocument();

    // Option selection
    const optionA = screen.getByText("Dot product of Query and Key");
    await user.click(optionA);

    // Displays success explanation
    expect(screen.getByText("Correct! Great retention.")).toBeInTheDocument();
    expect(screen.getByText("Self-attention computes dot products between queries and keys.")).toBeInTheDocument();
  });

  it("renders SidePeekBranchSheet using Drawer primitive and semantic tokens", async () => {
    const user = userEvent.setup();
    const onClose = vi.fn();
    const historyStack = [
      {
        nodeId: "node-2",
        excerpt: "Attention allows models to focus",
      },
    ];

    render(
      <SidePeekBranchSheet
        isOpen={true}
        onClose={onClose}
        historyStack={historyStack}
        historyIndex={0}
        onNavigateBack={vi.fn()}
        onNavigateForward={vi.fn()}
        onPushBranch={vi.fn()}
        onPromoteToPrimary={vi.fn()}
        onSendMessage={vi.fn()}
        tree={mockTree}
      />
    );

    expect(screen.getAllByText("Attention mechanism").length).toBeGreaterThan(0);
    expect(screen.getByRole("dialog", { name: "Attention mechanism" })).toBeInTheDocument();
    await user.click(screen.getByRole("button", { name: "Close drawer" }));
    expect(onClose).toHaveBeenCalledOnce();
  });

  it("forwards workspaceId in SidePeekBranchSheet so assistant messages expose the flashcard action", () => {
    const branchTree: ConversationTree = {
      ...mockTree,
      nodes: {
        ...mockTree.nodes,
        "node-2": {
          ...mockTree.nodes["node-2"],
          childrenIds: ["node-3"],
        },
        "node-3": {
          id: "node-3",
          parentId: "node-2",
          childrenIds: [],
          role: "assistant",
          content: "Self-attention computes weights between all tokens.",
          createdAt: "2026-09-10T00:03:00.000Z",
        },
      },
    };

    const historyStack = [
      {
        nodeId: "node-3",
        excerpt: "Attention allows models to focus",
      },
    ];

    render(
      <SidePeekBranchSheet
        isOpen={true}
        workspaceId="ws-123"
        onClose={vi.fn()}
        historyStack={historyStack}
        historyIndex={0}
        onNavigateBack={vi.fn()}
        onNavigateForward={vi.fn()}
        onPushBranch={vi.fn()}
        onPromoteToPrimary={vi.fn()}
        onSendMessage={vi.fn()}
        tree={branchTree}
      />
    );

    expect(screen.getByRole("button", { name: "Generate or review flashcards" })).toBeInTheDocument();
  });
});
