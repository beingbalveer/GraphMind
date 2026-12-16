import type { ConversationTree, TreeNode } from "@graphmind/shared";

/** The active node, falling back to the conversation root. */
export function selectedChatNode(tree: ConversationTree | null): TreeNode | null {
  if (!tree) return null;
  return tree.nodes[tree.activeNodeId] ?? tree.nodes[tree.rootNodeId] ?? null;
}

/**
 * Find the closest usable assistant response for the selected node: the node
 * itself when it is an assistant message, otherwise its nearest assistant
 * ancestor. Returns null for a prompt-only conversation or empty responses.
 */
export function nearestAssistantNode(
  tree: ConversationTree | null,
  nodeId?: string | null,
): TreeNode | null {
  if (!tree) return null;
  const start = (nodeId ? tree.nodes[nodeId] : null) ?? selectedChatNode(tree);
  if (!start) return null;
  let current: TreeNode | undefined = start;
  const visited = new Set<string>();
  while (current && !visited.has(current.id)) {
    visited.add(current.id);
    if (current.role === "assistant" && current.content.trim().length > 0) {
      return current;
    }
    current = current.parentId ? tree.nodes[current.parentId] : undefined;
  }
  return null;
}

/** Context target for quiz/branch actions: selected node, preferring an assistant ancestor. */
export function selectedContextNodeId(
  tree: ConversationTree | null,
  nodeId?: string | null,
): string | null {
  if (!tree) return null;
  const selected = (nodeId ? tree.nodes[nodeId] : null) ?? selectedChatNode(tree);
  if (!selected) return null;
  if (selected.role === "assistant" && selected.content.trim().length > 0) {
    return selected.id;
  }
  return nearestAssistantNode(tree, selected.id)?.id ?? selected.id;
}
