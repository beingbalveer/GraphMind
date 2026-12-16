import {
  Concept,
  ConceptCreateInput,
  ConceptUpdateInput,
  ConversationTree,
  FileAttachment,
  GapAnalysisResponse,
  NextTopicsResponse,
  TreeNode,
  WorkspaceMasteryHeatmap,
  WorkspaceMasterySummary,
  WorkspaceTimelineResponse,
} from "@graphmind/shared";
import { apiFetch, apiFetchBlob } from "./apiClient";
import {
  cacheGraphSnapshot,
  cacheWorkspaceChats,
  cacheWorkspaceMetadata,
  listCachedWorkspaces,
  readCachedGraphSnapshot,
  readCachedWorkspace,
  readCachedWorkspaceChats,
} from "@/lib/offline/graphCache";
import { markFreshData, markServedFromCache } from "@/lib/offline/status";
import type { ForkedFrom } from "./roadmapTypes";

const API_BASE_URL = process.env.NEXT_PUBLIC_API_URL || "";


export interface WorkspaceCurriculumSummary {
  roadmapId: string;
  revisionId?: string | null;
  title: string;
  status: string;
  totalTopics: number;
  completedTopics: number;
  progressPercent: number;
  sourceSnapshotRef?: string | null;
  forkedFrom?: ForkedFrom | null;
  originJobId?: string | null;
  updatedAt?: string | null;
}

export interface WorkspaceItem {
  id: string;
  name: string;
  description?: string | null;
  viewportX: number;
  viewportY: number;
  zoom: number;
  nodeCount: number;
  createdAt: string;
  updatedAt: string;
  curriculum?: WorkspaceCurriculumSummary | null;
}

export interface WorkspaceListResponse {
  workspaces: WorkspaceItem[];
  total: number;
}

export interface ChatItem {
  id: string;
  workspaceId: string;
  title: string;
  nodeCount: number;
  createdAt: string;
  updatedAt: string;
  activeNodeId?: string | null;
  pinned?: boolean;
  topicAssociation?: TopicChatAssociation | null;
}

/** Server verified TopicChat association; absent/null means an ordinary chat. */
export interface TopicChatAssociation {
  sessionId: string;
  topicId: string;
  title: string;
  archived: boolean;
}


export interface ChatListResponse {
  workspaceId: string;
  chats: ChatItem[];
  total: number;
}

export interface GraphSnapshotNode {
  id: string;
  workspaceId: string;
  parentId?: string | null;
  role: "user" | "assistant" | "system";
  content: string;
  highlightedContext?: string | null;
  provider?: string | null;
  model?: string | null;
  positionX: number;
  positionY: number;
  metadata: Record<string, unknown>;
  createdAt: string;
  updatedAt: string;
}

export interface GraphSnapshotEdge {
  id: string;
  workspaceId: string;
  sourceId: string;
  targetId: string;
  relationType: string;
  highlightedContext?: string | null;
  createdAt: string;
}

export interface GraphSnapshotResponse {
  workspace: WorkspaceItem;
  nodes: GraphSnapshotNode[];
  edges: GraphSnapshotEdge[];
  rootNodeId?: string | null;
  activeNodeId?: string | null;
}

export interface GraphDeltaPayload {
  workspaceUpdate?: {
    name?: string;
    description?: string;
    viewportX?: number;
    viewportY?: number;
    zoom?: number;
  };
  movedNodes?: Array<{
    id: string;
    positionX: number;
    positionY: number;
  }>;
}

export function snapshotToTree(snapshot: GraphSnapshotResponse): ConversationTree | null {
  if (!snapshot.nodes || snapshot.nodes.length === 0) return null;

  const nodesRecord: Record<string, TreeNode> = {};

  // First pass: build base node map
  for (const n of snapshot.nodes) {
    nodesRecord[n.id] = {
      id: n.id,
      parentId: n.parentId || null,
      childrenIds: [],
      role: n.role,
      content: n.content,
      highlightedContext: n.highlightedContext || null,
      provider: n.provider || null,
      model: n.model || null,
      createdAt: n.createdAt,
      metadata: n.metadata || {},
    };
  }

  // Second pass: wire children references
  for (const n of snapshot.nodes) {
    if (n.parentId && nodesRecord[n.parentId]) {
      nodesRecord[n.parentId].childrenIds.push(n.id);
    }
  }

  const rootId = snapshot.rootNodeId || snapshot.nodes[0].id;

  // Resolve activeId by strictly following the mainline conversation trunk (nodes without highlightedContext)
  let currentTrunkNode = nodesRecord[rootId];
  let mainlineLeafId = rootId;
  if (currentTrunkNode) {
    while (currentTrunkNode.childrenIds.length > 0) {
      const mainlineChildren = currentTrunkNode.childrenIds
        .map((id) => nodesRecord[id])
        .filter((n): n is typeof currentTrunkNode => Boolean(n && !n.highlightedContext));

      if (mainlineChildren.length === 0) break;
      const nextNode = mainlineChildren[mainlineChildren.length - 1];
      currentTrunkNode = nextNode;
      mainlineLeafId = nextNode.id;
    }
  }
  const activeId = mainlineLeafId;


  return {
    id: snapshot.workspace.id,
    rootNodeId: rootId,
    activeNodeId: activeId,
    nodes: nodesRecord,
    createdAt: snapshot.workspace.createdAt,
    updatedAt: snapshot.workspace.updatedAt,
  };
}

export async function fetchWorkspaces(): Promise<WorkspaceItem[]> {
  try {
    const data = await apiFetch<WorkspaceListResponse>("/workspaces?limit=50");
    return data.workspaces;
  } catch (err) {
    console.warn("Could not fetch workspaces from API, using local storage:", err);
    const cached = await listCachedWorkspaces().catch(() => []);
    if (cached.length) {
      markServedFromCache();
      return cached;
    }
    return [];
  }
}

/**
 * List the caller's workspaces, surfacing failures.
 *
 * Unlike {@link fetchWorkspaces}, which swallows errors and returns an empty
 * list, this variant rejects so a caller that must not misread "could not load"
 * as "nothing exists" (for example the save-copy flow deciding whether a
 * duplicate copy already exists) can fail safely instead of creating a
 * duplicate.
 */
export async function listWorkspaces(
  signal?: AbortSignal
): Promise<WorkspaceItem[]> {
  const data = await apiFetch<WorkspaceListResponse>("/workspaces?limit=50", {
    signal,
  });
  return data.workspaces;
}

/**
 * Lightweight workspace metadata fetch — no nodes/edges, so the shell can
 * render instantly on deep links. Falls back to null on failure.
 */
export async function fetchWorkspace(
  workspaceId: string,
): Promise<WorkspaceItem | null> {
  try {
    const workspace = await apiFetch<WorkspaceItem>(`/workspaces/${workspaceId}`);
    await cacheWorkspaceMetadata(workspaceId, workspace).catch(() => undefined);
    markFreshData();
    return workspace;
  } catch (err) {
    console.warn("Could not fetch workspace metadata:", err);
    const cached = await readCachedWorkspace(workspaceId).catch(() => null);
    if (cached) {
      markServedFromCache();
      return cached;
    }
    return null;
  }
}

export async function fetchWorkspaceCurricula(
  workspaceId: string,
): Promise<WorkspaceCurriculumSummary[]> {
  try {
    return await apiFetch<WorkspaceCurriculumSummary[]>(
      `/workspaces/${workspaceId}/learning-roadmaps`
    );
  } catch (err) {
    console.warn("Could not fetch workspace curricula:", err);
    return [];
  }
}

export async function createWorkspace(
  name: string,
  description?: string
): Promise<WorkspaceItem> {
  return apiFetch<WorkspaceItem>("/workspaces", {
    method: "POST",
    body: JSON.stringify({ name, description }),
  });
}

/**
 * Rename a workspace through the existing `PATCH /workspaces/{id}` contract.
 *
 * Resolves with the server's authoritative workspace (same id, new name) so the
 * caller reflects server truth; rejects on failure so the dashboard can surface
 * an actionable error (for example a viewer or non-member denial).
 */
export async function renameWorkspace(
  workspaceId: string,
  name: string
): Promise<WorkspaceItem> {
  return apiFetch<WorkspaceItem>(`/workspaces/${workspaceId}`, {
    method: "PATCH",
    body: JSON.stringify({ name }),
  });
}

export async function seedDemoWorkspace(): Promise<{ workspaceId: string; initialChatId: string }> {
  return apiFetch<{ workspaceId: string; initialChatId: string }>("/workspaces/seed", {
    method: "POST",
  });
}

export async function fetchWorkspaceChats(workspaceId: string): Promise<ChatItem[]> {
  try {
    const data = await apiFetch<ChatListResponse>(`/workspaces/${workspaceId}/chats`);
    await cacheWorkspaceChats(workspaceId, data.chats).catch(() => undefined);
    return data.chats;
  } catch (err) {
    console.warn("Could not fetch chats for workspace:", err);
    const cached = await readCachedWorkspaceChats(workspaceId).catch(() => null);
    if (cached !== null) {
      markServedFromCache();
      return cached;
    }
    return [];
  }
}

/**
 * List a workspace's conversation trees, surfacing failures.
 *
 * Unlike {@link fetchWorkspaceChats}, which swallows errors and returns an empty
 * list, this variant rejects so the caller can distinguish "no conversations"
 * from "could not load" and offer a retry. It is scoped to the authorized
 * workspace; the server never returns another workspace's rows or the
 * protected roadmap anchor row.
 */
export async function listWorkspaceChats(
  workspaceId: string,
  signal?: AbortSignal
): Promise<ChatItem[]> {
  const data = await apiFetch<ChatListResponse>(`/workspaces/${workspaceId}/chats`, {
    signal,
  });
  return data.chats;
}

export interface CreateNodePayload {
  id?: string;
  parentId?: string | null;
  role: "user" | "assistant" | "system";
  content: string;
  highlightedContext?: string | null;
  provider?: string | null;
  model?: string | null;
  positionX?: number;
  positionY?: number;
  metadata?: Record<string, unknown>;
  collaboration?: {
    actorId?: string;
    clock?: number;
    opId?: string;
  };
}

export async function addNodeToWorkspace(
  workspaceId: string,
  payload: CreateNodePayload
): Promise<GraphSnapshotNode | null> {
  try {
    return await apiFetch<GraphSnapshotNode>(`/workspaces/${workspaceId}/nodes`, {
      method: "POST",
      body: JSON.stringify({
        id: payload.id,
        parentId: payload.parentId || null,
        role: payload.role,
        content: payload.content,
        highlightedContext: payload.highlightedContext || null,
        provider: payload.provider || null,
        model: payload.model || null,
        positionX: payload.positionX || 0,
        positionY: payload.positionY || 0,
        metadata: payload.metadata || {},
        ...(payload.collaboration ? { collaboration: payload.collaboration } : {}),
      }),
    });
  } catch (err) {
    console.warn("Failed to persist node to workspace:", err);
    return null;
  }
}

/** Persist a node and surface failures when streaming must wait for ancestry. */
export async function persistWorkspaceChatNode(
  workspaceId: string,
  payload: CreateNodePayload & { id: string },
): Promise<GraphSnapshotNode> {
  return apiFetch<GraphSnapshotNode>(`/workspaces/${workspaceId}/nodes`, {
    method: "POST",
    body: JSON.stringify({
      id: payload.id,
      parentId: payload.parentId ?? null,
      role: payload.role,
      content: payload.content,
      highlightedContext: payload.highlightedContext ?? null,
      provider: payload.provider ?? null,
      model: payload.model ?? null,
      positionX: payload.positionX ?? 0,
      positionY: payload.positionY ?? 0,
      metadata: payload.metadata ?? {},
      ...(payload.collaboration ? { collaboration: payload.collaboration } : {}),
    }),
  });
}

export async function deleteWorkspaceBranch(
  workspaceId: string,
  nodeId: string
): Promise<boolean> {
  try {
    await apiFetch(`/workspaces/${workspaceId}/nodes/${nodeId}`, {
      method: "DELETE",
    });
    return true;
  } catch (error) {
    console.error("Failed to delete branch:", error);
    return false;
  }
}

export async function updateWorkspaceNodeMetadata(
  workspaceId: string,
  nodeId: string,
  metadata: Record<string, unknown>
): Promise<boolean> {
  try {
    await apiFetch(`/workspaces/${workspaceId}/nodes/${nodeId}`, {
      method: "PATCH",
      body: JSON.stringify({ metadata }),
    });
    return true;
  } catch {
    return false;
  }
}

export async function updateWorkspaceNodeContent(
  workspaceId: string,
  nodeId: string,
  content: string
): Promise<boolean> {
  try {
    await apiFetch(`/workspaces/${workspaceId}/nodes/${nodeId}`, {
      method: "PATCH",
      body: JSON.stringify({ content }),
    });
    return true;
  } catch {
    return false;
  }
}

export async function deleteWorkspaceChat(
  workspaceId: string,
  chatRootId: string
): Promise<boolean> {
  try {
    await apiFetch(`/workspaces/${workspaceId}/chats/${chatRootId}`, {
      method: "DELETE",
    });
    return true;
  } catch {
    return false;
  }
}

export async function renameWorkspaceChat(
  workspaceId: string,
  chatRootId: string,
  newTitle: string
): Promise<boolean> {
  try {
    await apiFetch(`/workspaces/${workspaceId}/chats/${chatRootId}`, {
      method: "PATCH",
      body: JSON.stringify({ title: newTitle }),
    });
    return true;
  } catch {
    return false;
  }
}

export async function togglePinWorkspaceChat(
  workspaceId: string,
  chatRootId: string,
  pinned: boolean
): Promise<boolean> {
  try {
    await apiFetch(`/workspaces/${workspaceId}/chats/${chatRootId}`, {
      method: "PATCH",
      body: JSON.stringify({ pinned }),
    });
    return true;
  } catch {
    return false;
  }
}


export async function fetchGraphSnapshot(
  workspaceId: string,
  rootId?: string
): Promise<GraphSnapshotResponse | null> {
  try {
    const endpoint = rootId
      ? `/workspaces/${workspaceId}/graph?root_id=${encodeURIComponent(rootId)}`
      : `/workspaces/${workspaceId}/graph`;
    const snapshot = await apiFetch<GraphSnapshotResponse>(endpoint);
    await cacheGraphSnapshot(workspaceId, rootId, snapshot).catch(() => undefined);
    markFreshData();
    return snapshot;
  } catch {
    const cached = await readCachedGraphSnapshot(workspaceId, rootId).catch(() => null);
    if (cached) {
      markServedFromCache();
      return cached;
    }
    return null;
  }
}

export async function saveGraphDelta(
  workspaceId: string,
  delta: GraphDeltaPayload
): Promise<boolean> {
  try {
    await apiFetch(`/workspaces/${workspaceId}/delta`, {
      method: "POST",
      body: JSON.stringify(delta),
    });
    return true;
  } catch {
    return false;
  }
}

export async function deleteWorkspace(workspaceId: string): Promise<boolean> {
  try {
    await apiFetch(`/workspaces/${workspaceId}`, {
      method: "DELETE",
    });
    return true;
  } catch {
    return false;
  }
}

export interface WorkspaceExportNode {
  id: string;
  parentId?: string | null;
  role: string;
  content: string;
  highlightedContext?: string | null;
  provider?: string | null;
  model?: string | null;
  createdAt?: string;
  updatedAt?: string;
}

export interface WorkspaceExportEdge {
  id: string;
  sourceId: string;
  targetId: string;
  relationType: string;
  highlightedContext?: string | null;
  createdAt?: string;
}

export interface WorkspaceExportConcept {
  id: string;
  name: string;
  description?: string | null;
  masteryLevel: string;
  confidenceScore: number;
  timesQuizzed?: number;
  timesCorrect?: number;
  createdAt?: string;
  updatedAt?: string;
}

export interface WorkspaceExportFlashcard {
  id: string;
  sourceNodeId: string;
  question: string;
  answer: string;
  position: number;
  createdAt?: string;
  updatedAt?: string;
}

export interface WorkspaceExportArchive {
  exportVersion: string;
  exportedAt: string;
  workspace: { id: string; name: string; description?: string | null } & Record<
    string,
    unknown
  >;
  counts: {
    nodes: number;
    edges: number;
    concepts: number;
    flashcards: number;
    files: number;
  };
  nodes?: WorkspaceExportNode[];
  edges?: WorkspaceExportEdge[];
  concepts?: WorkspaceExportConcept[];
  flashcards?: WorkspaceExportFlashcard[];
  files?: Array<Record<string, unknown>>;
  [key: string]: unknown;
}

/**
 * LSI-045: fetch the server-owned, versioned JSON archive of a workspace's
 * caller-owned data. Credentials and internal storage are never included.
 */
export async function exportWorkspace(
  workspaceId: string
): Promise<WorkspaceExportArchive> {
  return apiFetch<WorkspaceExportArchive>(`/workspaces/${workspaceId}/export`);
}

export type WorkspaceExportFormat = "markdown" | "pdf" | "apkg" | "mermaid";

export interface WorkspaceExportDownload {
  blob: Blob;
  filename: string;
  mediaType: string;
}

/**
 * Download a workspace export in one of the supported formats (BD-120).
 * Returns the raw Blob and the server-provided filename; callers surface
 * failures so the UI can offer a retry.
 */
export async function fetchWorkspaceExport(
  workspaceId: string,
  format: WorkspaceExportFormat,
): Promise<WorkspaceExportDownload> {
  const response = await apiFetchBlob(`/workspaces/${workspaceId}/export/${format}`, {
    method: "GET",
  });
  const blob = await response.blob();
  const disposition = response.headers.get("content-disposition") || "";
  const filenameMatch = /filename="?([^";]+)"?/i.exec(disposition);
  const fallbackName: Record<WorkspaceExportFormat, string> = {
    markdown: "graphmind_notes.md",
    pdf: "graphmind_study_guide.pdf",
    apkg: "graphmind_flashcards.apkg",
    mermaid: "graphmind_graph.mmd",
  };
  return {
    blob,
    filename: filenameMatch?.[1] || fallbackName[format],
    mediaType: response.headers.get("content-type") || blob.type,
  };
}

export interface WorkspaceImportProvenance {
  kind: string;
  title: string;
  source_url?: string | null;
  filename?: string | null;
  fetched_at: string;
  chunk_count: number;
  extraction_method: string;
  source_type?: string | null;
  [key: string]: unknown;
}

export interface WorkspaceImportResult {
  workspaceId: string;
  rootNodeId: string;
  kind: string;
  title: string;
  provenance: WorkspaceImportProvenance;
  createdNodes: number;
  createdEdges: number;
  createdConcepts: number;
  chunkCount: number;
  warnings: string[];
  extractionMethod: string;
}

/**
 * Import a YouTube URL, article URL or GitHub README URL into a workspace as a
 * persisted provenance-tagged graph draft (BD-120).
 */
export async function importWorkspaceUrl(
  workspaceId: string,
  sourceUrl: string,
): Promise<WorkspaceImportResult> {
  return apiFetch<WorkspaceImportResult>(`/workspaces/${workspaceId}/import`, {
    method: "POST",
    body: JSON.stringify({ sourceUrl }),
  });
}

/**
 * Import an uploaded PDF/TXT/Markdown document into a workspace graph draft.
 */
export async function importWorkspaceFile(
  workspaceId: string,
  file: File,
): Promise<WorkspaceImportResult> {
  const formData = new FormData();
  formData.append("file", file);
  return apiFetch<WorkspaceImportResult>(`/workspaces/${workspaceId}/import`, {
    method: "POST",
    body: formData,
  });
}

export async function uploadWorkspaceFile(
  workspaceId: string,
  file: File
): Promise<FileAttachment | null> {
  try {
    const formData = new FormData();
    formData.append("file", file);

    const data = await apiFetch<Record<string, any>>(
      `/workspaces/${workspaceId}/files/upload`,
      {
        method: "POST",
        body: formData,
      }
    );
    const resolvedUrl = data.url
      ? (data.url.startsWith("http") ? data.url : `${API_BASE_URL}${data.url}`)
      : undefined;

    return {
      id: data.id,
      name: data.name,
      sizeBytes: data.sizeBytes,
      mimeType: data.mimeType,
      fileCategory: data.fileCategory,
      url: resolvedUrl,
      extractedText: data.extractedText,
    };
  } catch (err) {
    console.warn("Error uploading file to workspace:", err);
    return null;
  }
}

export function resolveFileUrl(url?: string): string {
  if (!url) return "";
  if (url.startsWith("http://") || url.startsWith("https://") || url.startsWith("data:")) {
    return url;
  }
  return `${API_BASE_URL}${url.startsWith("/") ? "" : "/"}${url}`;
}

export async function fetchWorkspaceFiles(
  workspaceId: string,
  category?: string
): Promise<FileAttachment[]> {
  try {
    const query = category ? `?category=${encodeURIComponent(category)}` : "";
    const files = await apiFetch<FileAttachment[]>(
      `/workspaces/${workspaceId}/files${query}`
    );
    return files.map((f) => ({
      ...f,
      url: f.url ? resolveFileUrl(f.url) : resolveFileUrl(`/api/v1/workspaces/${workspaceId}/files/${f.id}/download`),
    }));
  } catch (err) {
    console.warn("Error fetching workspace files:", err);
    return [];
  }
}

export async function deleteWorkspaceFile(
  workspaceId: string,
  fileId: string
): Promise<boolean> {
  try {
    await apiFetch(`/workspaces/${workspaceId}/files/${fileId}`, {
      method: "DELETE",
    });
    return true;
  } catch {
    return false;
  }
}

// ---------------------------------------------------------
// Phase 6 Knowledge Mastery & Concept APIs
// ---------------------------------------------------------

export async function getWorkspaceMastery(
  workspaceId: string,
  stalenessDays: number = 14
): Promise<WorkspaceMasterySummary | null> {
  try {
    return await apiFetch<WorkspaceMasterySummary>(
      `/workspaces/${workspaceId}/mastery?staleness_days=${stalenessDays}`
    );
  } catch (err) {
    console.warn("Error fetching workspace mastery summary:", err);
    return null;
  }
}

export async function getWorkspaceMasteryHeatmap(
  workspaceId: string,
  stalenessDays: number = 14
): Promise<WorkspaceMasteryHeatmap | null> {
  try {
    return await apiFetch<WorkspaceMasteryHeatmap>(
      `/workspaces/${workspaceId}/mastery/heatmap?staleness_days=${stalenessDays}`
    );
  } catch (err) {
    console.warn("Error fetching workspace mastery heatmap:", err);
    return null;
  }
}

export async function listWorkspaceConcepts(
  workspaceId: string,
  limit: number = 100
): Promise<Concept[]> {
  try {
    return await apiFetch<Concept[]>(
      `/workspaces/${workspaceId}/concepts?limit=${limit}`
    );
  } catch (err) {
    console.warn("Error listing workspace concepts:", err);
    return [];
  }
}

export async function createWorkspaceConcept(
  workspaceId: string,
  data: ConceptCreateInput
): Promise<Concept | null> {
  try {
    return await apiFetch<Concept>(
      `/workspaces/${workspaceId}/concepts`,
      {
        method: "POST",
        body: JSON.stringify(data),
      }
    );
  } catch (err) {
    console.warn("Error creating workspace concept:", err);
    return null;
  }
}

export async function updateWorkspaceConcept(
  workspaceId: string,
  conceptId: string,
  data: ConceptUpdateInput
): Promise<Concept | null> {
  try {
    return await apiFetch<Concept>(
      `/workspaces/${workspaceId}/concepts/${conceptId}`,
      {
        method: "PATCH",
        body: JSON.stringify(data),
      }
    );
  } catch (err) {
    console.warn("Error updating workspace concept:", err);
    return null;
  }
}

export async function linkNodeConcepts(
  workspaceId: string,
  nodeId: string,
  conceptIds: string[]
): Promise<Concept[]> {
  try {
    return await apiFetch<Concept[]>(
      `/workspaces/${workspaceId}/nodes/${nodeId}/concepts`,
      {
        method: "POST",
        body: JSON.stringify({ conceptIds }),
      }
    );
  } catch (err) {
    console.warn("Error linking node concepts:", err);
    return [];
  }
}

export async function getNodeConcepts(
  workspaceId: string,
  nodeId: string
): Promise<Concept[]> {
  try {
    return await apiFetch<Concept[]>(
      `/workspaces/${workspaceId}/nodes/${nodeId}/concepts`
    );
  } catch (err) {
    console.warn("Error getting node concepts:", err);
    return [];
  }
}

export async function getWorkspaceKnowledgeGaps(
  workspaceId: string,
  stalenessDays: number = 14
): Promise<GapAnalysisResponse | null> {
  try {
    return await apiFetch<GapAnalysisResponse>(
      `/workspaces/${workspaceId}/curator/gaps?staleness_days=${stalenessDays}`
    );
  } catch (err) {
    console.warn("Error fetching knowledge gaps:", err);
    return null;
  }
}

export async function adoptKnowledgeGap(
  workspaceId: string,
  gapId: string,
  initialMasteryLevel: string = "unexplored"
): Promise<Concept | null> {
  try {
    return await apiFetch<Concept>(
      `/workspaces/${workspaceId}/curator/gaps/${encodeURIComponent(gapId)}/adopt`,
      {
        method: "POST",
        body: JSON.stringify({ initialMasteryLevel }),
      }
    );
  } catch (err) {
    console.warn("Error adopting knowledge gap:", err);
    return null;
  }
}

export async function getNextTopicRecommendations(
  workspaceId: string,
  limit: number = 3
): Promise<NextTopicsResponse | null> {
  try {
    return await apiFetch<NextTopicsResponse>(
      `/workspaces/${workspaceId}/curator/next-topics?limit=${limit}`
    );
  } catch (err) {
    console.warn("Error fetching next topic recommendations:", err);
    return null;
  }
}

export async function getWorkspaceTimeline(
  workspaceId: string
): Promise<WorkspaceTimelineResponse | null> {
  try {
    return await apiFetch<WorkspaceTimelineResponse>(
      `/workspaces/${workspaceId}/curator/timeline`
    );
  } catch (err) {
    console.warn("Error fetching workspace timeline:", err);
    return null;
  }
}
