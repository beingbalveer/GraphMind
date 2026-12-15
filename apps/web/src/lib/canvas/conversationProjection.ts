import type { ConversationTree, TreeNode } from "@graphmind/shared";
import { extractConversationThreads } from "../threadUtils";
import type { CanvasGraph, CanvasItem } from "./types";

function excerpt(content: string): string {
  return content.replace(/!?\[([^\]]*)\]\([^)]*\)/g, "$1")
    .replace(/(\*\*|__|~~)(.*?)\1/g, "$2")
    .replace(/`([^`]+)`/g, "$1").replace(/^#{1,6}\s+/gm, "")
    .replace(/\s+/g, " ").trim().slice(0, 240);
}

/** Keep readable evidence and ancestry; malformed timestamps are undated. */
export function filterConversationByTime(tree: ConversationTree, cutoff: string): ConversationTree {
  const limit = Date.parse(cutoff);
  if (!Number.isFinite(limit)) return tree;
  const visible = new Set<string>([tree.rootNodeId]);
  for (const node of Object.values(tree.nodes)) {
    const date = Date.parse(node.createdAt);
    if (Number.isFinite(date) && date > limit) continue;
    let current: TreeNode | undefined = node;
    const visited = new Set<string>();
    while (current && !visited.has(current.id)) {
      visited.add(current.id);
      visible.add(current.id);
      current = current.parentId ? tree.nodes[current.parentId] : undefined;
    }
  }
  return { ...tree, nodes: Object.fromEntries(Object.entries(tree.nodes).filter(([id]) => visible.has(id))) };
}

export function isChallengeNode(node: TreeNode): boolean {
  return node.metadata?.nodeType === "challenge";
}

/**
 * Split challenge nodes out of the conversation tree while keeping their
 * descendants reachable. Challenge descendants become branch continuations of
 * the nearest non-challenge ancestor, preserving sibling order and origin.
 */
function splitChallengeNodes(tree: ConversationTree): {
  normalTree: ConversationTree;
  continuationRootIds: Set<string>;
} {
  const challengeIds = new Set(
    Object.values(tree.nodes).filter(isChallengeNode).map((node) => node.id),
  );
  if (challengeIds.size === 0) {
    return { normalTree: tree, continuationRootIds: new Set() };
  }
  const nearestNormalAncestor = (node: TreeNode): string | null => {
    let parentId = node.parentId;
    const visited = new Set<string>([node.id]);
    while (parentId) {
      if (visited.has(parentId)) return null;
      visited.add(parentId);
      const parent = tree.nodes[parentId];
      if (!parent) return parentId;
      if (!challengeIds.has(parentId)) return parentId;
      parentId = parent.parentId;
    }
    return null;
  };
  const continuationRootIds = new Set<string>();
  const nodes: Record<string, TreeNode> = {};
  for (const [id, node] of Object.entries(tree.nodes)) {
    if (challengeIds.has(id)) continue;
    const parentWasChallenge = Boolean(
      node.parentId && challengeIds.has(node.parentId),
    );
    if (parentWasChallenge) continuationRootIds.add(id);
    nodes[id] = {
      ...node,
      parentId: parentWasChallenge ? nearestNormalAncestor(node) : node.parentId,
      childrenIds: [],
    };
  }
  const flattenChildren = (
    sourceId: string,
    output: string[],
    seen: Set<string>,
    visiting: Set<string>,
  ) => {
    if (visiting.has(sourceId)) return;
    visiting.add(sourceId);
    const source = tree.nodes[sourceId];
    if (source) {
      for (const childId of source.childrenIds) {
        if (!tree.nodes[childId]) continue;
        if (challengeIds.has(childId)) {
          flattenChildren(childId, output, seen, visiting);
          continue;
        }
        if (seen.has(childId)) continue;
        seen.add(childId);
        output.push(childId);
      }
    }
    visiting.delete(sourceId);
  };
  for (const node of Object.values(nodes)) {
    flattenChildren(node.id, node.childrenIds, new Set(), new Set());
  }
  return { normalTree: { ...tree, nodes }, continuationRootIds };
}

/** Selection/streaming flags never choose the mainline or alter graph topology. */
export function projectConversation(tree: ConversationTree): CanvasGraph {
  const challengeNodes = Object.values(tree.nodes).filter(isChallengeNode);
  const { normalTree, continuationRootIds } = splitChallengeNodes(tree);
  const { threads } = extractConversationThreads(
    normalTree,
    undefined,
    false,
    continuationRootIds,
  );
  const origins = new Set(threads.flatMap(thread => thread.sourceMessageId ? [thread.sourceMessageId] : []));
  const items: CanvasItem[] = [];
  const messageToSegment = new Map<string, string>();
  const firstOrigins = new Map<string, string>();
  const links: CanvasGraph["links"] = [];

  for (const thread of threads) {
    const chunks: TreeNode[][] = [];
    let chunk: TreeNode[] = [];
    for (const message of thread.messages) {
      chunk.push(message);
      if (origins.has(message.id)) { chunks.push(chunk); chunk = []; }
    }
    if (chunk.length) chunks.push(chunk);
    let previous: CanvasItem | undefined;
    for (const [order, messages] of chunks.entries()) {
      const last = messages[messages.length - 1];
      const item: CanvasItem = {
        id: `segment:${messages[0].id}`, kind: "conversation", title: thread.title,
        summary: excerpt(last.content),
        itemIds: messages.map(message => message.id), selectionId: last.id,
        lane: thread.parentThreadId ? "side" : "spine",
        parentId: previous?.id ?? null, originId: previous?.selectionId ?? thread.sourceMessageId ?? null,
        order, threadId: thread.id,
      };
      for (const id of item.itemIds) messageToSegment.set(id, item.id);
      if (previous) links.push({ id: `${previous.id}->${item.id}`, source: previous.id, target: item.id, kind: "sequence" });
      else if (thread.sourceMessageId) firstOrigins.set(item.id, thread.sourceMessageId);
      items.push(item);
      previous = item;
    }
  }
  for (const item of items) {
    const origin = firstOrigins.get(item.id);
    if (!origin) continue;
    const parent = messageToSegment.get(origin);
    if (!parent || parent === item.id) continue;
    item.parentId = parent;
    links.push({ id: `${parent}->${item.id}`, source: parent, target: item.id, kind: "containment" });
  }
  if (challengeNodes.length > 0) {
    const itemById = new Map(items.map((item) => [item.id, item]));
    const challengeItemByNode = new Map<string, string>();
    const orderedChallengeNodes = challengeNodes.sort(
      (a, b) => (a.createdAt || "").localeCompare(b.createdAt || "") || a.id.localeCompare(b.id),
    );
    for (const node of orderedChallengeNodes) {
      const parentSegmentId = node.parentId ? messageToSegment.get(node.parentId) ?? null : null;
      const parentChallengeItemId = node.parentId
        ? challengeItemByNode.get(node.parentId) ?? null
        : null;
      const parentId = parentSegmentId ?? parentChallengeItemId;
      const parentItem = parentId ? itemById.get(parentId) : undefined;
      const language =
        typeof node.metadata?.language === "string" && node.metadata.language.trim()
          ? node.metadata.language.trim()
          : "";
      const title = excerpt(node.content).slice(0, 80) || "Code challenge";
      const item: CanvasItem = {
        id: `challenge:${node.id}`,
        kind: "challenge",
        title,
        summary: excerpt(node.content),
        metaLabel: language,
        itemIds: [node.id],
        selectionId: node.id,
        lane: "side",
        parentId,
        originId: node.parentId ?? null,
        order: (parentItem?.order ?? 0) + 1,
        threadId: node.id,
      };
      itemById.set(item.id, item);
      challengeItemByNode.set(node.id, item.id);
      if (parentId) {
        links.push({
          id: `${parentId}->${item.id}`,
          source: parentId,
          target: item.id,
          kind: "containment",
        });
      }
      items.push(item);
    }
  }
  return {
    items: items.sort((a, b) => (a.lane === b.lane ? a.order - b.order || a.id.localeCompare(b.id) : a.lane === "spine" ? -1 : 1)),
    links: links.sort((a, b) => a.id.localeCompare(b.id)),
  };
}
