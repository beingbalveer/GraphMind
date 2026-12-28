import { describe, expect, it } from "vitest";
import type { ConversationTree } from "@graphmind/shared";
import { buildPromptSuggestions } from "../promptSuggestions";

function tree(overrides: Partial<ConversationTree> = {}): ConversationTree {
  return {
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
        content: "Write-Ahead Logging keeps changes durable before pages are written.",
        createdAt: "2026-12-15T00:01:00Z",
      },
    },
    ...overrides,
  };
}

describe("buildPromptSuggestions", () => {
  it("returns 2–3 strong suggestions for an actionable conversation", () => {
    const suggestions = buildPromptSuggestions({
      tree: tree(),
      workspaceId: "ws_1",
    });
    expect(suggestions.map((item) => item.label)).toEqual([
      "Quiz me",
      "Summarize this branch",
      "Generate flashcards",
    ]);
    expect(suggestions[0]).toMatchObject({
      kind: "quiz",
      parentNodeId: "a1",
    });
    expect(suggestions[0].prompt).toContain("active-recall check");
    expect(suggestions[1]).toMatchObject({ kind: "summarize", parentNodeId: "a1" });
    expect(suggestions[2]).toMatchObject({ kind: "flashcards", nodeId: "a1" });
  });

  it("hides flashcards without a workspace and keeps at least two actions", () => {
    const suggestions = buildPromptSuggestions({
      tree: tree(),
      workspaceId: null,
    });
    expect(suggestions.map((item) => item.kind)).toEqual(["quiz", "summarize"]);
  });

  it("returns nothing while streaming, for empty trees, or without an assistant response", () => {
    expect(buildPromptSuggestions({ tree: null, workspaceId: "ws_1" })).toEqual([]);
    expect(
      buildPromptSuggestions({ tree: tree(), workspaceId: "ws_1", isStreaming: true }),
    ).toEqual([]);
    const promptOnly: ConversationTree = {
      ...tree(),
      activeNodeId: "root",
      nodes: {
        root: {
          id: "root",
          parentId: null,
          childrenIds: [],
          role: "user",
          content: "Only a prompt",
          createdAt: "2026-12-15T00:00:00Z",
        },
      },
    };
    expect(buildPromptSuggestions({ tree: promptOnly, workspaceId: "ws_1" })).toEqual([]);
  });

  it("derives a sibling comparison follow-up and keeps the chip count at three", () => {
    const branchTree = tree({
      activeNodeId: "a2",
      nodes: {
        ...tree().nodes,
        root: { ...tree().nodes.root, childrenIds: ["a1", "a2"] },
        a2: {
          id: "a2",
          parentId: "root",
          childrenIds: [],
          role: "assistant",
          content: "An alternative explanation of durability.",
          createdAt: "2026-12-15T00:02:00Z",
        },
      },
    });
    const suggestions = buildPromptSuggestions({
      tree: branchTree,
      workspaceId: "ws_1",
    });
    expect(suggestions).toHaveLength(3);
    expect(suggestions.map((item) => item.kind)).toEqual([
      "quiz",
      "follow-up",
      "flashcards",
    ]);
    expect(suggestions[1].label).toBe("Compare branches");
    expect(suggestions[1].prompt).toContain("Write-Ahead Logging");
  });

  it("derives a concept review follow-up from a branch context", () => {
    const branchTree = tree({
      activeNodeId: "branch",
      nodes: {
        ...tree().nodes,
        a1: { ...tree().nodes.a1, childrenIds: ["branch"] },
        branch: {
          id: "branch",
          parentId: "a1",
          childrenIds: [],
          role: "user",
          content: "Explain durability",
          highlightedContext: "Write-ahead logging",
          createdAt: "2026-12-15T00:02:00Z",
        },
      },
    });
    const suggestions = buildPromptSuggestions({
      tree: branchTree,
      workspaceId: null,
    });
    expect(suggestions).toHaveLength(3);
    expect(suggestions[1].label).toBe("Review this concept");
    expect(suggestions[1].prompt).toContain("Write-ahead logging");
  });
});
