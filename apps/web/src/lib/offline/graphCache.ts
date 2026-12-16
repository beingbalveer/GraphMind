import type { CanvasKind } from "@/lib/canvasApi";
import type {
  ChatItem,
  GraphSnapshotResponse,
  WorkspaceItem,
} from "@/lib/workspaceApi";
import {
  clearOfflineDatabase,
  getGraphSnapshotRecord,
  getPendingWriteRecord,
  getWorkspaceCacheRecord,
  listPendingWriteRecords,
  listWorkspaceCacheRecords,
  putGraphSnapshotRecord,
  putPendingWriteRecord,
  putWorkspaceCacheRecord,
  deletePendingWriteRecord,
  type CachedGraphSnapshot,
  type CachedWorkspaceMeta,
  type PendingCanvasWriteRecord,
} from "./db";
import { markFreshData, setQueueStatus } from "./status";

const WORKSPACE_KEY = "*";

export function graphSnapshotKey(workspaceId: string, chatId?: string): string {
  return `${workspaceId}:${chatId ?? WORKSPACE_KEY}`;
}

export function workspaceCacheKey(workspaceId: string): string {
  return workspaceId;
}

export async function cacheGraphSnapshot(
  workspaceId: string,
  chatId: string | undefined,
  snapshot: GraphSnapshotResponse,
): Promise<void> {
  const key = graphSnapshotKey(workspaceId, chatId);
  const record: CachedGraphSnapshot = {
    key,
    workspaceId,
    chatId: chatId ?? WORKSPACE_KEY,
    snapshot,
    cachedAt: Date.now(),
  };
  await putGraphSnapshotRecord(record);
  if (snapshot.workspace?.id) {
    await cacheWorkspaceMetadata(workspaceId, snapshot.workspace);
  }
}

export async function readCachedGraphSnapshot(
  workspaceId: string,
  chatId?: string,
): Promise<GraphSnapshotResponse | null> {
  const record = await getGraphSnapshotRecord(graphSnapshotKey(workspaceId, chatId));
  return record?.snapshot ?? null;
}

export async function cacheWorkspaceMetadata(
  workspaceId: string,
  workspace: WorkspaceItem,
  chats?: ChatItem[],
): Promise<void> {
  const key = workspaceCacheKey(workspaceId);
  const existing = chats === undefined ? await getWorkspaceCacheRecord(key) : null;
  const record: CachedWorkspaceMeta = {
    key,
    workspaceId,
    workspace,
    chats: chats ?? existing?.chats ?? null,
    cachedAt: Date.now(),
  };
  await putWorkspaceCacheRecord(record);
}

export async function cacheWorkspaceChats(
  workspaceId: string,
  chats: ChatItem[],
): Promise<void> {
  const key = workspaceCacheKey(workspaceId);
  const existing = await getWorkspaceCacheRecord(key);
  await putWorkspaceCacheRecord({
    key,
    workspaceId,
    workspace: existing?.workspace ?? null,
    chats,
    cachedAt: Date.now(),
  });
}

export async function readCachedWorkspace(
  workspaceId: string,
): Promise<WorkspaceItem | null> {
  const record = await getWorkspaceCacheRecord(workspaceCacheKey(workspaceId));
  return record?.workspace ?? null;
}

export async function readCachedWorkspaceChats(
  workspaceId: string,
): Promise<ChatItem[] | null> {
  const record = await getWorkspaceCacheRecord(workspaceCacheKey(workspaceId));
  return record?.chats ?? null;
}

export async function listCachedWorkspaces(): Promise<WorkspaceItem[]> {
  const records = await listWorkspaceCacheRecords();
  return records
    .filter((record): record is CachedWorkspaceMeta & { workspace: WorkspaceItem } =>
      Boolean(record.workspace),
    )
    .sort((a, b) => b.cachedAt - a.cachedAt)
    .map((record) => record.workspace);
}

export async function cachePendingCanvasWrite(
  record: PendingCanvasWriteRecord,
): Promise<void> {
  await putPendingWriteRecord(record);
}

export async function readPendingCanvasWrite(
  key: string,
): Promise<PendingCanvasWriteRecord | null> {
  return getPendingWriteRecord(key);
}

export async function readAllPendingCanvasWrites(): Promise<PendingCanvasWriteRecord[]> {
  return listPendingWriteRecords();
}

export async function deletePendingCanvasWrite(key: string): Promise<void> {
  await deletePendingWriteRecord(key);
  const remaining = await listPendingWriteRecords();
  setQueueStatus(
    remaining.length,
    remaining.some((record) => record.conflict),
  );
}

export async function clearOfflineCache(): Promise<void> {
  await clearOfflineDatabase();
  setQueueStatus(0, false);
  markFreshData();
}

export function canvasWriteStorageKey(
  workspaceId: string,
  chatId: string,
  kind: CanvasKind,
): string {
  return JSON.stringify([workspaceId, chatId, kind]);
}
