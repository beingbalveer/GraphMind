import type { CanvasGraph, CanvasItem } from "./types";
import type { Concept } from "@graphmind/shared";

export interface CollapsedGraphView {
  graph: CanvasGraph;
  /** Items hidden because they are descendants of a collapsed node. */
  hiddenIds: Set<string>;
  /** Number of descendants replaced by the summary badge on each collapsed node. */
  hiddenCounts: Record<string, number>;
}

function buildAdjacency(graph: CanvasGraph) {
  const ids = new Set(graph.items.map((item) => item.id));
  const children = new Map<string, Set<string>>();
  const parents = new Map<string, Set<string>>();
  const add = (parent: string, child: string) => {
    if (!ids.has(parent) || !ids.has(child) || parent === child) return;
    if (!children.has(parent)) children.set(parent, new Set());
    if (!parents.has(child)) parents.set(child, new Set());
    children.get(parent)!.add(child);
    parents.get(child)!.add(parent);
  };
  for (const link of graph.links) add(link.source, link.target);
  for (const item of graph.items) {
    if (item.parentId) add(item.parentId, item.id);
  }
  return { ids, children, parents };
}

function reachable(
  start: string,
  adjacency: Map<string, Set<string>>,
  excludeSelf = true,
): Set<string> {
  const visited = new Set<string>();
  const stack = [...(adjacency.get(start) ?? [])];
  while (stack.length) {
    const id = stack.pop()!;
    if ((excludeSelf && id === start) || visited.has(id)) continue;
    visited.add(id);
    for (const next of adjacency.get(id) ?? []) stack.push(next);
  }
  return visited;
}

/** Hide descendants of collapsed nodes without mutating stored positions. */
export function applyCollapse(
  graph: CanvasGraph,
  collapsedIds: Iterable<string>,
): CollapsedGraphView {
  const collapsed = new Set(collapsedIds);
  const { ids, children } = buildAdjacency(graph);
  const hiddenIds = new Set<string>();
  const hiddenCounts: Record<string, number> = {};

  for (const id of collapsed) {
    if (!ids.has(id)) continue;
    const descendants = reachable(id, children);
    hiddenCounts[id] = descendants.size;
    for (const descendant of descendants) hiddenIds.add(descendant);
  }

  const items = graph.items.filter((item) => !hiddenIds.has(item.id));
  const visible = new Set(items.map((item) => item.id));
  const links = graph.links.filter(
    (link) => visible.has(link.source) && visible.has(link.target),
  );
  return { graph: { items, links }, hiddenIds, hiddenCounts };
}

/** Ancestors + descendants of the focused node; null when no focus applies. */
export function focusBranchIds(
  graph: CanvasGraph,
  focusNodeId: string | null | undefined,
): Set<string> | null {
  if (!focusNodeId) return null;
  const { ids, children, parents } = buildAdjacency(graph);
  if (!ids.has(focusNodeId)) return null;
  const included = new Set<string>([focusNodeId]);
  for (const id of reachable(focusNodeId, parents)) included.add(id);
  for (const id of reachable(focusNodeId, children)) included.add(id);
  return included;
}

export type MinimapZone = "mastered" | "explored" | "ghost";

export const MINIMAP_ZONES: MinimapZone[] = ["mastered", "explored", "ghost"];

export const MINIMAP_ZONE_LABELS: Record<MinimapZone, string> = {
  mastered: "Mastered",
  explored: "Explored",
  ghost: "Unexplored or stale",
};

export const MINIMAP_ZONE_COLORS: Record<MinimapZone, string> = {
  mastered: "var(--canvas-minimap-mastered)",
  explored: "var(--canvas-minimap-explored)",
  ghost: "var(--canvas-minimap-ghost)",
};

/**
 * Classify a canvas item for the smart minimap:
 * mastered (all linked concepts mastered), explored (any active learning),
 * or ghost (no concepts, unexplored, or stale).
 */
export function minimapZone(
  item: CanvasItem,
  concepts: Concept[] | null | undefined,
): MinimapZone {
  const linked = (concepts ?? []).filter((concept) =>
    concept.nodeIds?.some((id) => item.itemIds.includes(id)),
  );
  if (linked.length === 0) return "ghost";
  if (linked.every((concept) => concept.masteryLevel === "mastered")) {
    return "mastered";
  }
  if (
    linked.some((concept) =>
      ["explored", "quizzed", "mastered"].includes(concept.masteryLevel),
    )
  ) {
    return "explored";
  }
  return "ghost";
}

export function minimapZoneColor(zone: MinimapZone): string {
  return MINIMAP_ZONE_COLORS[zone];
}
