import Dexie, { type Table } from "dexie";
import type { CanvasLayout } from "@/lib/canvas/types";
import type { CanvasKind } from "@/lib/canvasApi";
import type {
  ChatItem,
  GraphSnapshotResponse,
  WorkspaceItem,
} from "@/lib/workspaceApi";
import { setStorageAvailable } from "./status";

export interface CachedGraphSnapshot {
  key: string;
  workspaceId: string;
  chatId: string;
  snapshot: GraphSnapshotResponse;
  cachedAt: number;
}

export interface CachedWorkspaceMeta {
  key: string;
  workspaceId: string;
  workspace: WorkspaceItem | null;
  chats: ChatItem[] | null;
  cachedAt: number;
}

export interface PendingCanvasWriteRecord {
  key: string;
  workspaceId: string;
  chatId: string;
  kind: CanvasKind;
  layout: CanvasLayout;
  baseRevision: number;
  operationId: string;
  updatedAt: number;
  conflict: boolean;
}

class GraphMindOfflineDatabase extends Dexie {
  graphSnapshots!: Table<CachedGraphSnapshot, string>;
  workspaceCache!: Table<CachedWorkspaceMeta, string>;
  pendingCanvasWrites!: Table<PendingCanvasWriteRecord, string>;

  constructor() {
    super("graphmind-offline-v1");
    this.version(1).stores({
      graphSnapshots: "key, workspaceId, cachedAt",
      workspaceCache: "key, workspaceId, cachedAt",
      pendingCanvasWrites: "key, updatedAt",
    });
  }
}

const memory = {
  graphSnapshots: new Map<string, CachedGraphSnapshot>(),
  workspaceCache: new Map<string, CachedWorkspaceMeta>(),
  pendingCanvasWrites: new Map<string, PendingCanvasWriteRecord>(),
};

let database: GraphMindOfflineDatabase | null = null;
let databaseUnavailable = false;

function getDatabase(): GraphMindOfflineDatabase | null {
  if (databaseUnavailable) return null;
  try {
    if (typeof indexedDB === "undefined" || indexedDB === null) {
      setStorageAvailable(false);
      return null;
    }
    if (!database) database = new GraphMindOfflineDatabase();
    return database;
  } catch {
    setStorageAvailable(false);
    return null;
  }
}

async function withFallback<T>(
  dexieOperation: (db: GraphMindOfflineDatabase) => Promise<T>,
  fallback: () => T,
): Promise<T> {
  const db = getDatabase();
  if (!db) return fallback();
  try {
    const result = await dexieOperation(db);
    setStorageAvailable(true);
    return result;
  } catch {
    setStorageAvailable(false);
    return fallback();
  }
}

export function isOfflineStorageAvailable(): boolean {
  try {
    return typeof indexedDB !== "undefined" && indexedDB !== null && !databaseUnavailable;
  } catch {
    return false;
  }
}

export function detectOfflineStorageSupport(): boolean {
  const available = isOfflineStorageAvailable();
  setStorageAvailable(available);
  return available;
}

export async function putGraphSnapshotRecord(record: CachedGraphSnapshot): Promise<void> {
  memory.graphSnapshots.set(record.key, record);
  await withFallback(
    (db) => db.graphSnapshots.put(record),
    () => undefined,
  );
}

export async function getGraphSnapshotRecord(key: string): Promise<CachedGraphSnapshot | null> {
  const fallback = () => memory.graphSnapshots.get(key) ?? null;
  const result = await withFallback(
    async (db) => {
      const stored = await db.graphSnapshots.get(key);
      return stored ?? memory.graphSnapshots.get(key) ?? null;
    },
    fallback,
  );
  return result ?? null;
}

export async function putWorkspaceCacheRecord(record: CachedWorkspaceMeta): Promise<void> {
  memory.workspaceCache.set(record.key, record);
  await withFallback(
    (db) => db.workspaceCache.put(record),
    () => undefined,
  );
}

export async function getWorkspaceCacheRecord(key: string): Promise<CachedWorkspaceMeta | null> {
  const fallback = () => memory.workspaceCache.get(key) ?? null;
  const result = await withFallback(
    async (db) => {
      const stored = await db.workspaceCache.get(key);
      return stored ?? memory.workspaceCache.get(key) ?? null;
    },
    fallback,
  );
  return result ?? null;
}

export async function listWorkspaceCacheRecords(): Promise<CachedWorkspaceMeta[]> {
  const fallback = () => Array.from(memory.workspaceCache.values());
  return withFallback(
    async (db) => {
      const stored = await db.workspaceCache.toArray();
      const merged = new Map(stored.map((record) => [record.key, record]));
      for (const record of memory.workspaceCache.values()) merged.set(record.key, record);
      return Array.from(merged.values());
    },
    fallback,
  );
}

export async function putPendingWriteRecord(record: PendingCanvasWriteRecord): Promise<void> {
  memory.pendingCanvasWrites.set(record.key, record);
  await withFallback(
    (db) => db.pendingCanvasWrites.put(record),
    () => undefined,
  );
}

export async function getPendingWriteRecord(key: string): Promise<PendingCanvasWriteRecord | null> {
  const fallback = () => memory.pendingCanvasWrites.get(key) ?? null;
  const result = await withFallback(
    async (db) => {
      const stored = await db.pendingCanvasWrites.get(key);
      return stored ?? memory.pendingCanvasWrites.get(key) ?? null;
    },
    fallback,
  );
  return result ?? null;
}

export async function listPendingWriteRecords(): Promise<PendingCanvasWriteRecord[]> {
  const fallback = () => Array.from(memory.pendingCanvasWrites.values());
  return withFallback(
    async (db) => {
      const stored = await db.pendingCanvasWrites.toArray();
      const merged = new Map(stored.map((record) => [record.key, record]));
      for (const record of memory.pendingCanvasWrites.values()) merged.set(record.key, record);
      return Array.from(merged.values());
    },
    fallback,
  );
}

export async function deletePendingWriteRecord(key: string): Promise<void> {
  memory.pendingCanvasWrites.delete(key);
  await withFallback(
    (db) => db.pendingCanvasWrites.delete(key),
    () => undefined,
  );
}

export async function clearOfflineDatabase(): Promise<void> {
  memory.graphSnapshots.clear();
  memory.workspaceCache.clear();
  memory.pendingCanvasWrites.clear();
  await withFallback(
    async (db) => {
      await Promise.all([
        db.graphSnapshots.clear(),
        db.workspaceCache.clear(),
        db.pendingCanvasWrites.clear(),
      ]);
    },
    () => undefined,
  );
  if (typeof localStorage !== "undefined") {
    try {
      const staleKeys: string[] = [];
      for (let index = 0; index < localStorage.length; index += 1) {
        const key = localStorage.key(index);
        if (key?.startsWith("graphmind:canvas-draft:")) staleKeys.push(key);
      }
      staleKeys.forEach((key) => localStorage.removeItem(key));
    } catch {
      // Restricted storage does not block logout.
    }
  }
}

/** Test-only reset: closes the cached Dexie handle and removes the database. */
export async function __resetOfflineStorageForTests(): Promise<void> {
  try {
    if (database) {
      database.close();
      await Dexie.delete("graphmind-offline-v1").catch(() => undefined);
    }
  } catch {
    // Ignore cleanup failures in tests.
  }
  database = null;
  databaseUnavailable = false;
  memory.graphSnapshots.clear();
  memory.workspaceCache.clear();
  memory.pendingCanvasWrites.clear();
}
