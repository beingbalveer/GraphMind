import { describe, expect, it } from "vitest";
import type { CanvasGraph, CanvasItem } from "../types";
import {
  applyCollapse,
  focusBranchIds,
  minimapZone,
  minimapZoneColor,
} from "../graphViewState";
import type { Concept } from "@graphmind/shared";

const item = (id: string, parentId: string | null = null, itemIds = [id]): CanvasItem => ({
  id,
  kind: "conversation",
  title: id,
  itemIds,
  selectionId: itemIds[itemIds.length - 1],
  lane: parentId ? "side" : "spine",
  parentId,
  originId: parentId,
  order: 0,
});

const graph: CanvasGraph = {
  items: [
    item("segment:r", null, ["r", "a"]),
    item("segment:x", "segment:r", ["x"]),
    item("segment:y", "segment:r", ["y"]),
    item("segment:z", "segment:x", ["z"]),
  ],
  links: [
    { id: "r->x", source: "segment:r", target: "segment:x", kind: "containment" },
    { id: "r->y", source: "segment:r", target: "segment:y", kind: "containment" },
    { id: "x->z", source: "segment:x", target: "segment:z", kind: "sequence" },
  ],
};

const concept = (id: string, masteryLevel: Concept["masteryLevel"], nodeIds: string[]): Concept => ({
  id,
  workspaceId: "w",
  name: id,
  masteryLevel,
  confidenceScore: 0.5,
  timesQuizzed: 0,
  timesCorrect: 0,
  nodeIds,
  createdAt: "2026-12-15T00:00:00Z",
  updatedAt: "2026-12-15T00:00:00Z",
});

describe("canvas collapse and focus view helpers", () => {
  it("collapses a subtree into its collapsed ancestor with hidden counts", () => {
    const collapsed = applyCollapse(graph, ["segment:x"]);
    expect(collapsed.graph.items.map((entry) => entry.id)).toEqual([
      "segment:r",
      "segment:x",
      "segment:y",
    ]);
    expect([...collapsed.hiddenIds]).toEqual(["segment:z"]);
    expect(collapsed.hiddenCounts).toEqual({ "segment:x": 1 });
    expect(collapsed.graph.links.map((link) => link.id)).toEqual(["r->x", "r->y"]);
    // The original graph stays immutable for position reconciliation.
    expect(graph.items).toHaveLength(4);
  });

  it("handles nested collapse, repeated ids, missing ids and cycles defensively", () => {
    const cyclic: CanvasGraph = {
      items: [item("a"), item("b", "a"), item("c", "b")],
      links: [
        { id: "a->b", source: "a", target: "b", kind: "sequence" },
        { id: "b->c", source: "b", target: "c", kind: "sequence" },
        { id: "c->a", source: "c", target: "a", kind: "sequence" },
      ],
    };
    const collapsed = applyCollapse(cyclic, ["a", "a", "missing"]);
    expect(collapsed.graph.items.map((entry) => entry.id)).toEqual(["a"]);
    expect(collapsed.hiddenCounts).toEqual({ a: 2 });
    expect(applyCollapse(graph, []).graph).toEqual(graph);
  });

  it("computes the focused ancestor and descendant branch, excluding siblings", () => {
    expect(focusBranchIds(graph, null)).toBeNull();
    expect(focusBranchIds(graph, "missing")).toBeNull();
    expect([...(focusBranchIds(graph, "segment:x") ?? [])].sort()).toEqual([
      "segment:r",
      "segment:x",
      "segment:z",
    ]);
    expect([...(focusBranchIds(graph, "segment:r") ?? [])].sort()).toEqual([
      "segment:r",
      "segment:x",
      "segment:y",
      "segment:z",
    ]);
  });

  it("classifies smart minimap zones from linked mastery concepts", () => {
    const master = item("segment:r", null, ["r", "a"]);
    const explored = item("segment:x", "segment:r", ["x"]);
    const ghost = item("segment:y", "segment:r", ["y"]);
    const stale = item("segment:z", "segment:x", ["z"]);
    const concepts = [
      concept("c-master", "mastered", ["a"]),
      concept("c-explored", "explored", ["x"]),
      concept("c-stale", "stale", ["z"]),
    ];
    expect(minimapZone(master, concepts)).toBe("mastered");
    expect(minimapZone(explored, concepts)).toBe("explored");
    expect(minimapZone(ghost, concepts)).toBe("ghost");
    expect(minimapZone(stale, concepts)).toBe("ghost");
    expect(minimapZone(master, undefined)).toBe("ghost");
    expect(new Set([
      minimapZoneColor("mastered"),
      minimapZoneColor("explored"),
      minimapZoneColor("ghost"),
    ]).size).toBe(3);
  });
});
