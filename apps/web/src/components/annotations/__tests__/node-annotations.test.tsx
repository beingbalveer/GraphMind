import React from "react";
import { render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it, vi } from "vitest";
import { ConversationTree } from "@graphmind/shared";

import { NodeAnnotations } from "../NodeAnnotations";
import { collectAnnotationsForNodeIds } from "../AnnotationIndicator";
import { ChatMessage } from "@/components/chat/ChatMessage";
import { SidePeekBranchSheet } from "@/components/chat/SidePeekBranchSheet";
import { insertPersistedNodeIntoTree } from "@/hooks/useChatStream";
import type { NodeAnnotation } from "@/lib/annotationApi";

const userNode = {
  id: "user-1",
  parentId: null,
  childrenIds: ["assistant-1"],
  role: "user" as const,
  content: "Explain write-ahead logging.",
  createdAt: "2026-12-15T00:00:00.000Z",
};

const assistantNode = {
  id: "assistant-1",
  parentId: "user-1",
  childrenIds: [],
  role: "assistant" as const,
  content: "WAL writes redo records before data pages.",
  createdAt: "2026-12-15T00:01:00.000Z",
};

const rootAssistantNode = {
  id: "assistant-root",
  parentId: null,
  childrenIds: [],
  role: "assistant" as const,
  content: "Welcome to the workspace.",
  createdAt: "2026-12-15T00:00:00.000Z",
};

function makeAnnotation(
  overrides: Partial<NodeAnnotation> = {}
): NodeAnnotation {
  return {
    id: "ann_1",
    workspaceId: "ws_1",
    nodeId: "assistant-1",
    userId: "user_1",
    type: "note",
    content: "Remember the journal analogy",
    createdAt: "2026-12-15T00:02:00Z",
    updatedAt: "2026-12-15T00:02:00Z",
    ...overrides,
  };
}

describe("NodeAnnotations panel", () => {
  it("creates all annotation types and validates required content", async () => {
    const user = userEvent.setup();
    const onCreate = vi.fn().mockResolvedValue(undefined);
    render(
      <NodeAnnotations nodeId="assistant-1" annotations={[]} onCreate={onCreate} />
    );

    expect(screen.getByText("No personal annotations yet.")).toBeVisible();
    const textarea = screen.getByRole("textbox", { name: "Annotation content" });

    // Note requires content.
    await user.click(screen.getByRole("button", { name: "Add annotation" }));
    expect(onCreate).not.toHaveBeenCalled();
    expect(screen.getByRole("alert")).toHaveTextContent(
      "Add some text for a note or insight."
    );

    await user.type(textarea, "WAL is a journal");
    await user.click(screen.getByRole("button", { name: "Add annotation" }));
    await waitFor(() =>
      expect(onCreate).toHaveBeenCalledWith({
        type: "note",
        content: "WAL is a journal",
      })
    );
    await waitFor(() => expect(textarea).toHaveValue(""));

    // Insight requires content too.
    await user.click(screen.getByRole("tab", { name: "Insight" }));
    await user.click(screen.getByRole("button", { name: "Add annotation" }));
    expect(onCreate).toHaveBeenCalledTimes(1);

    await user.type(textarea, "Like a lab notebook");
    await user.click(screen.getByRole("button", { name: "Add annotation" }));
    await waitFor(() =>
      expect(onCreate).toHaveBeenLastCalledWith({
        type: "insight",
        content: "Like a lab notebook",
      })
    );

    // Confusion and mastery allow empty content.
    await user.click(screen.getByRole("tab", { name: "Confusion" }));
    await user.click(screen.getByRole("button", { name: "Add annotation" }));
    await waitFor(() =>
      expect(onCreate).toHaveBeenLastCalledWith({
        type: "confusion",
        content: "",
      })
    );

    await user.click(screen.getByRole("tab", { name: "Mastery" }));
    await user.click(screen.getByRole("button", { name: "Add annotation" }));
    await waitFor(() =>
      expect(onCreate).toHaveBeenLastCalledWith({
        type: "mastery",
        content: "",
      })
    );
  });

  it("edits and deletes existing annotations with accessible controls", async () => {
    const user = userEvent.setup();
    const onUpdate = vi.fn().mockResolvedValue(undefined);
    const onDelete = vi.fn().mockResolvedValue(undefined);
    const annotation = makeAnnotation();
    render(
      <NodeAnnotations
        nodeId="assistant-1"
        annotations={[annotation]}
        onUpdate={onUpdate}
        onDelete={onDelete}
      />
    );

    expect(screen.getByText("Personal note")).toBeVisible();
    expect(screen.getByText("Remember the journal analogy")).toBeVisible();

    await user.click(
      screen.getByRole("button", { name: "Edit personal note annotation" })
    );
    const textarea = screen.getByRole("textbox", { name: "Annotation content" });
    expect(textarea).toHaveValue("Remember the journal analogy");
    await user.clear(textarea);
    await user.type(textarea, "Updated personal note");
    await user.click(screen.getByRole("button", { name: "Save changes" }));
    await waitFor(() =>
      expect(onUpdate).toHaveBeenCalledWith("ann_1", {
        type: "note",
        content: "Updated personal note",
      })
    );

    await user.click(
      screen.getByRole("button", { name: "Delete personal note annotation" })
    );
    const dialog = await screen.findByRole("alertdialog");
    await user.click(
      within(dialog).getByRole("button", { name: "Delete annotation" })
    );
    await waitFor(() => expect(onDelete).toHaveBeenCalledWith("ann_1"));
  });
});

describe("ChatMessage annotations and re-explain actions", () => {
  it("shows indicators and annotation panel on user and assistant nodes", async () => {
    const user = userEvent.setup();
    const onCreateAnnotation = vi.fn().mockResolvedValue(undefined);
    const annotation = makeAnnotation({ nodeId: "user-1" });

    const { unmount } = render(
      <ChatMessage
        message={userNode}
        annotations={[annotation]}
        onCreateAnnotation={onCreateAnnotation}
      />
    );

    expect(
      screen.getByRole("status", {
        name: "1 annotation: 1 personal note",
      })
    ).toBeVisible();
    const toggle = screen.getByRole("button", { name: "Annotations" });
    expect(toggle).toHaveAttribute("aria-expanded", "false");
    await user.click(toggle);
    expect(toggle).toHaveAttribute("aria-expanded", "true");
    expect(
      screen.getByRole("region", { name: "Node annotations" })
    ).toBeVisible();
    expect(screen.getByText("Remember the journal analogy")).toBeVisible();

    await user.click(screen.getByRole("tab", { name: "Mastery" }));
    await user.type(
      screen.getByRole("textbox", { name: "Annotation content" }),
      "I can explain WAL"
    );
    await user.click(screen.getByRole("button", { name: "Add annotation" }));
    await waitFor(() =>
      expect(onCreateAnnotation).toHaveBeenCalledWith("user-1", {
        type: "mastery",
        content: "I can explain WAL",
      })
    );

    unmount();
    render(
      <ChatMessage
        message={assistantNode}
        annotations={[
          makeAnnotation({
            id: "ann_2",
            type: "mastery",
            content: "I can explain this",
          }),
        ]}
        onCreateAnnotation={onCreateAnnotation}
      />
    );
    expect(
      screen.getByRole("status", {
        name: "1 annotation: 1 mastery mark",
      })
    ).toBeVisible();
    expect(screen.getByRole("button", { name: "Annotations" })).toBeVisible();
  });

  it("offers all five re-explain angles and invokes the callback", async () => {
    const user = userEvent.setup();
    const onReexplain = vi.fn();

    render(
      <ChatMessage message={assistantNode} onReexplain={onReexplain} />
    );

    const angles: Array<[string, string]> = [
      ["Simpler language", "simpler"],
      ["More technical depth", "technical"],
      ["With code examples", "code_examples"],
      ["With a visual/diagram description", "visual"],
      ["As a step-by-step tutorial", "tutorial"],
    ];

    for (const [label, id] of angles) {
      await user.click(
        screen.getByRole("button", { name: "Re-explain differently" })
      );
      await user.click(screen.getByRole("menuitem", { name: label }));
      expect(onReexplain).toHaveBeenLastCalledWith("assistant-1", id);
    }
  });

  it("hides re-explain for streaming, user, and rootless assistant nodes, and surfaces errors", () => {
    const onReexplain = vi.fn();
    const { unmount } = render(
      <ChatMessage
        message={{ ...assistantNode, isStreaming: true }}
        onReexplain={onReexplain}
      />
    );
    expect(
      screen.queryByRole("button", { name: "Re-explain differently" })
    ).not.toBeInTheDocument();
    unmount();

    render(<ChatMessage message={userNode} onReexplain={onReexplain} />);
    expect(
      screen.queryByRole("button", { name: "Re-explain differently" })
    ).not.toBeInTheDocument();
    unmount();

    render(
      <ChatMessage message={rootAssistantNode} onReexplain={onReexplain} />
    );
    expect(
      screen.queryByRole("button", { name: "Re-explain differently" })
    ).not.toBeInTheDocument();
    unmount();

    render(
      <ChatMessage
        message={assistantNode}
        onReexplain={onReexplain}
        isReexplaining
        reexplainError="Configure a model provider before re-explaining this response."
      />
    );
    expect(
      screen.getByRole("button", { name: "Re-explain differently" })
    ).toBeDisabled();
    expect(screen.getByRole("alert")).toHaveTextContent(
      "Configure a model provider before re-explaining this response."
    );
  });
});

describe("Side peek annotations and re-explain wiring", () => {
  it("opens the newly created sibling via the side-peek history stack", async () => {
    const user = userEvent.setup({ pointerEventsCheck: 0 });
    const onReexplain = vi.fn().mockResolvedValue("assistant-sibling");
    const onPushBranch = vi.fn();
    const tree: ConversationTree = {
      id: "tree-1",
      rootNodeId: "user-1",
      activeNodeId: "assistant-1",
      createdAt: "2026-12-15T00:00:00.000Z",
      updatedAt: "2026-12-15T00:00:00.000Z",
      nodes: {
        "user-1": {
          ...userNode,
          highlightedContext: "WAL context",
        },
        "assistant-1": { ...assistantNode },
      },
    };
    render(
      <SidePeekBranchSheet
        tree={tree}
        isOpen
        historyStack={[{ nodeId: "assistant-1", excerpt: "WAL context" }]}
        historyIndex={0}
        workspaceId="ws-1"
        annotationsByNode={{
          "assistant-1": [
            makeAnnotation({ nodeId: "assistant-1", content: "Side note" }),
          ],
        }}
        onReexplain={onReexplain}
        onClose={vi.fn()}
        onNavigateBack={vi.fn()}
        onNavigateForward={vi.fn()}
        onPushBranch={onPushBranch}
        onPromoteToPrimary={vi.fn()}
        onSendMessage={vi.fn()}
      />
    );

    expect(
      screen.getByRole("status", { name: "1 annotation: 1 personal note" })
    ).toBeVisible();
    await user.click(
      screen.getByRole("button", { name: "Re-explain differently" })
    );
    await user.click(screen.getByRole("menuitem", { name: "Simpler language" }));
    expect(onReexplain).toHaveBeenCalledWith("assistant-1", "simpler");
    await waitFor(() =>
      expect(onPushBranch).toHaveBeenCalledWith(
        "assistant-sibling",
        "Re-explained: simpler"
      )
    );
  });
});

describe("Annotation indicators on canvas and persisted tree insertion", () => {
  it("collects unique annotations for a canvas item's node ids", () => {
    const annotationsByNode = {
      "node-a": [makeAnnotation({ id: "ann-a", nodeId: "node-a" })],
      "node-b": [
        makeAnnotation({ id: "ann-b1", nodeId: "node-b", type: "confusion" }),
        makeAnnotation({ id: "ann-b2", nodeId: "node-b", type: "insight" }),
      ],
    };
    const collected = collectAnnotationsForNodeIds(annotationsByNode, [
      "node-a",
      "node-b",
      "node-a",
    ]);
    expect(collected.map((annotation) => annotation.id)).toEqual([
      "ann-a",
      "ann-b1",
      "ann-b2",
    ]);
    expect(collectAnnotationsForNodeIds(undefined, ["node-a"])).toEqual([]);
  });

  it("inserts a persisted sibling without removing or overwriting the original", () => {
    const tree: ConversationTree = {
      id: "tree-1",
      rootNodeId: "user-1",
      activeNodeId: "assistant-1",
      createdAt: "2026-12-15T00:00:00.000Z",
      updatedAt: "2026-12-15T00:00:00.000Z",
      nodes: {
        "user-1": { ...userNode },
        "assistant-1": { ...assistantNode },
      },
    };

    const updated = insertPersistedNodeIntoTree(tree, {
      id: "assistant-reexplain",
      parentId: "user-1",
      role: "assistant",
      content: "Simpler explanation",
      provider: "mock",
      model: "mock-model",
      metadata: {
        reexplain: true,
        reexplainAngle: "simpler",
        reexplainSourceNodeId: "assistant-1",
      },
      createdAt: "2026-12-15T00:05:00.000Z",
    });

    expect(updated.activeNodeId).toBe("assistant-reexplain");
    expect(updated.nodes["assistant-1"]).toEqual(tree.nodes["assistant-1"]);
    expect(updated.nodes["assistant-reexplain"]?.parentId).toBe("user-1");
    expect(updated.nodes["user-1"].childrenIds).toEqual([
      "assistant-1",
      "assistant-reexplain",
    ]);
    expect(updated.nodes["assistant-1"].childrenIds).toEqual([]);

    // Inserting the same persisted node again does not duplicate the child link.
    const again = insertPersistedNodeIntoTree(updated, {
      id: "assistant-reexplain",
      parentId: "user-1",
      role: "assistant",
      content: "Simpler explanation",
      metadata: { reexplain: true },
    });
    expect(again.nodes["user-1"].childrenIds).toEqual([
      "assistant-1",
      "assistant-reexplain",
    ]);

    const unselected = insertPersistedNodeIntoTree(
      tree,
      {
        id: "assistant-other",
        parentId: "user-1",
        role: "assistant",
        content: "Other angle",
      },
      { select: false }
    );
    expect(unselected.activeNodeId).toBe("assistant-1");
    expect(unselected.nodes["user-1"].childrenIds).toEqual([
      "assistant-1",
      "assistant-other",
    ]);
  });
});
