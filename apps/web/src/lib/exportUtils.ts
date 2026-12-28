import { ConversationTree, TreeNode, getNodeChildren } from "@graphmind/shared";
import type { WorkspaceExportArchive } from "./workspaceApi";

/**
 * Trigger browser file download with a given text content.
 */
function downloadFile(content: string, filename: string, mimeType: string) {
  downloadExportBlob(new Blob([content], { type: mimeType }), filename);
}

/**
 * Trigger a browser download for a text or binary Blob.
 */
export function downloadExportBlob(blob: Blob, filename: string) {
  const url = URL.createObjectURL(blob);
  const a = document.createElement("a");
  a.href = url;
  a.download = filename;
  document.body.appendChild(a);
  a.click();
  document.body.removeChild(a);
  URL.revokeObjectURL(url);
}

/**
 * Export conversation tree to formatted JSON file.
 */
export function exportTreeToJson(tree: ConversationTree | null, title = "graphmind_export") {
  if (!tree) return;
  const jsonContent = JSON.stringify(tree, null, 2);
  const filename = `${title.toLowerCase().replace(/[^a-z0-9]/g, "_")}_graph.json`;
  downloadFile(jsonContent, filename, "application/json");
}

/**
 * LSI-045: download the server-owned, versioned workspace archive as JSON.
 * The archive already omits credentials and internal storage fields.
 */
export function exportWorkspaceArchive(archive: unknown, title = "graphmind_workspace") {
  const filename = `${title.toLowerCase().replace(/[^a-z0-9]/g, "_")}_workspace_export.json`;
  downloadFile(JSON.stringify(archive, null, 2), filename, "application/json");
}

/**
 * Export conversation tree to Obsidian-compatible Markdown with [[wikilinks]] and branch hierarchy.
 */
export function exportTreeToMarkdown(
  tree: ConversationTree | null,
  workspaceTitle = "GraphMind Research"
) {
  if (!tree || !tree.rootNodeId || !tree.nodes[tree.rootNodeId]) return;

  const lines: string[] = [];
  lines.push(`# ${workspaceTitle}`);
  lines.push(`\n> **Exported from GraphMind** — AI-native Knowledge Graph\n`);
  lines.push(`---\n`);

  function formatSubtree(node: TreeNode, depth: number) {
    const heading = "#".repeat(Math.min(depth + 2, 6));
    const roleTitle =
      node.role === "user" ? "User Prompt" : `Assistant Response (${node.model || "AI"})`;

    lines.push(`${heading} ${roleTitle} — Node \`${node.id.slice(0, 8)}\``);

    if (node.highlightedContext) {
      lines.push(`> 🌿 **Context:** *"${node.highlightedContext}"*\n`);
    }

    if (node.parentId && tree?.nodes[node.parentId]) {
      lines.push(`**Parent Branch:** [[Node-${node.parentId.slice(0, 8)}]]\n`);
    }

    lines.push(node.content);
    lines.push(`\n---\n`);

    const children = tree ? getNodeChildren(tree, node.id) : [];
    for (const child of children) {
      formatSubtree(child, depth + 1);
    }
  }

  const root = tree.nodes[tree.rootNodeId];
  formatSubtree(root, 0);

  const filename = `${workspaceTitle.toLowerCase().replace(/[^a-z0-9]/g, "_")}_notes.md`;
  downloadFile(lines.join("\n"), filename, "text/markdown");
}

function oneLine(value: string, limit = 160): string {
  const clean = (value || "").replace(/\s+/g, " ").trim();
  return clean.length <= limit ? clean : `${clean.slice(0, limit - 1).trimEnd()}…`;
}

function wikilinkTarget(value: string): string {
  const cleaned = (value || "").replace(/[\[\]|#^\n\r]+/g, " ").replace(/\s+/g, " ").trim();
  return cleaned.slice(0, 120) || "Untitled";
}

/**
 * Build an Obsidian-compatible Markdown outline from the allowlisted
 * server workspace export archive (FEATURE_RESEARCH §7.5).
 */
export function buildObsidianOutline(archive: WorkspaceExportArchive): string {
  const lines: string[] = [];
  const title = oneLine(String(archive.workspace?.name || "GraphMind Workspace"), 120);
  const nodes = archive.nodes ?? [];
  const edges = archive.edges ?? [];
  const concepts = archive.concepts ?? [];
  const flashcards = archive.flashcards ?? [];

  lines.push("---");
  lines.push(`title: "${title.replace(/"/g, "'")}"`);
  lines.push(`exported_at: ${archive.exportedAt ?? ""}`);
  lines.push(`export_version: "${archive.exportVersion ?? ""}"`);
  lines.push("---");
  lines.push("");
  lines.push(`# ${title}`);
  lines.push("");
  lines.push("> Exported from GraphMind — Obsidian-compatible workspace outline.");
  if (archive.workspace?.description) {
    lines.push("");
    lines.push(String(archive.workspace.description));
  }
  lines.push("");
  lines.push("## Workspace overview");
  lines.push("");
  lines.push(`- Nodes: ${archive.counts?.nodes ?? nodes.length}`);
  lines.push(`- Edges: ${archive.counts?.edges ?? edges.length}`);
  lines.push(`- Concepts: ${archive.counts?.concepts ?? concepts.length}`);
  lines.push(`- Flashcards: ${archive.counts?.flashcards ?? flashcards.length}`);
  lines.push(`- Files: ${archive.counts?.files ?? 0}`);
  lines.push("");

  if (concepts.length > 0) {
    lines.push("## Concepts");
    lines.push("");
    for (const concept of concepts) {
      const summary = concept.description ? ` — ${oneLine(concept.description)}` : "";
      lines.push(
        `- [[${wikilinkTarget(concept.name)}]] (\`${concept.masteryLevel ?? "explored"}\`, confidence ${Number(concept.confidenceScore ?? 0).toFixed(2)})${summary}`
      );
    }
    lines.push("");
  }

  const nodesById = new Map(nodes.map((node) => [node.id, node]));
  const children = new Map<string, typeof nodes>();
  const roots: typeof nodes = [];
  for (const node of nodes) {
    if (node.parentId && nodesById.has(node.parentId)) {
      const list = children.get(node.parentId) ?? [];
      list.push(node);
      children.set(node.parentId, list);
    } else {
      roots.push(node);
    }
  }
  const nodeLink = (id: string) => `[[Node-${id.slice(0, 8)}]]`;

  lines.push("## Graph outline");
  lines.push("");
  if (nodes.length === 0) {
    lines.push("_This workspace has no graph nodes yet._");
    lines.push("");
  }
  const visited = new Set<string>();
  const renderNode = (node: (typeof nodes)[number], depth: number) => {
    if (visited.has(node.id)) return;
    visited.add(node.id);
    const heading = "#".repeat(Math.min(depth + 3, 6));
    lines.push(`${heading} ${nodeLink(node.id)}`);
    lines.push("");
    lines.push(`- Role: \`${node.role}\``);
    if (node.parentId && nodesById.has(node.parentId)) {
      lines.push(`- Parent: ${nodeLink(node.parentId)}`);
    }
    if (node.provider || node.model) {
      lines.push(`- Model: \`${node.provider ?? "unknown"}\` / \`${node.model ?? "unknown"}\``);
    }
    lines.push("");
    if (node.content?.trim()) {
      lines.push(node.content.trim());
      lines.push("");
    }
    for (const child of children.get(node.id) ?? []) {
      renderNode(child, depth + 1);
    }
  };
  for (const root of roots) renderNode(root, 0);
  for (const node of nodes) {
    if (!visited.has(node.id)) renderNode(node, 0);
  }

  if (edges.length > 0) {
    lines.push("## Connections");
    lines.push("");
    for (const edge of edges) {
      if (nodesById.has(edge.sourceId) && nodesById.has(edge.targetId)) {
        lines.push(
          `- ${nodeLink(edge.sourceId)} --> ${nodeLink(edge.targetId)} (\`${edge.relationType}\`)`
        );
      }
    }
    lines.push("");
  }

  if (flashcards.length > 0) {
    lines.push("## Flashcards");
    lines.push("");
    flashcards.forEach((card, index) => {
      lines.push(`### Card ${index + 1}`);
      lines.push("");
      lines.push(`**Question:** ${card.question}`);
      lines.push("");
      lines.push(`**Answer:** ${card.answer}`);
      lines.push("");
    });
  }

  return `${lines.join("\n").trimEnd()}\n`;
}
