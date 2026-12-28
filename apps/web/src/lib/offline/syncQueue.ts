import { ApiError } from "@/lib/apiClient";
import { readCanvasLayout, writeCanvasLayout, type CanvasKind } from "@/lib/canvasApi";
import type { CanvasLayout } from "@/lib/canvas/types";
import type { PendingCanvasWriteRecord } from "./db";
import {
  cachePendingCanvasWrite,
  canvasWriteStorageKey,
  deletePendingCanvasWrite,
  readAllPendingCanvasWrites,
  readPendingCanvasWrite,
} from "./graphCache";
import { setQueueStatus } from "./status";

export type PendingCanvasWrite = PendingCanvasWriteRecord;
export { canvasWriteStorageKey } from "./graphCache";

export interface EnqueueCanvasWriteInput {
  workspaceId: string;
  chatId: string;
  kind: CanvasKind;
  layout: CanvasLayout;
  baseRevision: number;
  operationId?: string;
  now?: number;
}

export interface FlushResult {
  key: string;
  status: "synced" | "conflict" | "error";
  revision?: number;
  error?: unknown;
}

export type CanvasWriteSyncedListener = (
  record: PendingCanvasWrite,
  stored: { layout: CanvasLayout | null; revision: number },
) => void;

const syncedListeners = new Set<CanvasWriteSyncedListener>();
let activeFlush: Promise<FlushResult[]> | null = null;

export function createCanvasOperationId(): string {
  try {
    if (typeof crypto !== "undefined" && typeof crypto.randomUUID === "function") {
      return crypto.randomUUID();
    }
  } catch {
    // Fall through to a deterministic-enough fallback for restricted runtimes.
  }
  return `canvas-op-${Date.now()}-${Math.random().toString(36).slice(2, 10)}`;
}

export function canvasLayoutSignature(layout: CanvasLayout | null): string | null {
  if (!layout) return null;
  const positions = Object.entries(layout.positions)
    .sort(([a], [b]) => a.localeCompare(b))
    .map(([id, point]) => [id, point.x, point.y]);
  return JSON.stringify({
    version: layout.version,
    topologyKey: layout.topologyKey,
    positions,
    viewport: layout.viewport
      ? [layout.viewport.x, layout.viewport.y, layout.viewport.zoom]
      : null,
    collapsedNodeIds: [...(layout.collapsedNodeIds ?? [])].sort(),
    focusMode: Boolean(layout.focusMode),
    focusNodeId: layout.focusNodeId ?? null,
  });
}

async function refreshQueueStatus(): Promise<PendingCanvasWrite[]> {
  const records = await readAllPendingCanvasWrites();
  setQueueStatus(
    records.length,
    records.some((record) => record.conflict),
  );
  return records;
}

/**
 * Queue or coalesce the latest unsaved canvas layout for one canvas.
 * The first unsent base revision and operation id are retained so reconnects
 * never duplicate a write or silently overwrite a newer remote revision.
 */
export async function enqueueCanvasWrite(
  input: EnqueueCanvasWriteInput,
): Promise<PendingCanvasWrite> {
  const key = canvasWriteStorageKey(input.workspaceId, input.chatId, input.kind);
  const existing = await readPendingCanvasWrite(key);
  const record: PendingCanvasWrite = {
    key,
    workspaceId: input.workspaceId,
    chatId: input.chatId,
    kind: input.kind,
    layout: input.layout,
    baseRevision: existing ? existing.baseRevision : input.baseRevision,
    operationId: existing?.operationId ?? input.operationId ?? createCanvasOperationId(),
    updatedAt: input.now ?? Date.now(),
    conflict: false,
  };
  await cachePendingCanvasWrite(record);
  await refreshQueueStatus();
  return record;
}

export async function getPendingCanvasWrite(
  key: string,
): Promise<PendingCanvasWrite | null> {
  return readPendingCanvasWrite(key);
}

export async function listPendingCanvasWrites(): Promise<PendingCanvasWrite[]> {
  return readAllPendingCanvasWrites();
}

/**
 * Clear a pending write only when the acknowledged operation still matches the
 * newest queued payload. If newer edits were coalesced while the request was in
 * flight, keep them with the server's acknowledged revision as the next base.
 */
export async function acknowledgeCanvasWrite(
  key: string,
  operationId: string,
  sentLayout?: CanvasLayout,
  acknowledgedRevision?: number,
): Promise<void> {
  const current = await readPendingCanvasWrite(key);
  if (!current || current.operationId !== operationId) {
    await refreshQueueStatus();
    return;
  }
  if (
    sentLayout &&
    canvasLayoutSignature(current.layout) !== canvasLayoutSignature(sentLayout)
  ) {
    await cachePendingCanvasWrite({
      ...current,
      baseRevision: acknowledgedRevision ?? current.baseRevision,
      updatedAt: Date.now(),
    });
    await refreshQueueStatus();
    return;
  }
  await deletePendingCanvasWrite(key);
}

/**
 * Confirm a direct (non-queue) save acknowledged by the server. Removes a
 * matching queued payload; drops an older queued payload that predates the
 * acknowledged save (never replaying it over newer server state); only rebases
 * a payload queued after the save started.
 */
export async function confirmCanvasWriteAcknowledged(
  key: string,
  sentLayout: CanvasLayout,
  acknowledgedRevision: number,
  sentAt?: number,
): Promise<void> {
  const current = await readPendingCanvasWrite(key);
  if (!current) {
    await refreshQueueStatus();
    return;
  }
  if (canvasLayoutSignature(current.layout) === canvasLayoutSignature(sentLayout)) {
    await deletePendingCanvasWrite(key);
    return;
  }
  if (sentAt !== undefined && current.updatedAt <= sentAt) {
    await deletePendingCanvasWrite(key);
    return;
  }
  await cachePendingCanvasWrite({
    ...current,
    baseRevision: acknowledgedRevision,
    updatedAt: Date.now(),
  });
  await refreshQueueStatus();
}

export async function discardPendingCanvasWrite(key: string): Promise<void> {
  await deletePendingCanvasWrite(key);
}

export async function markCanvasWriteConflict(
  key: string,
  operationId?: string,
): Promise<void> {
  const current = await readPendingCanvasWrite(key);
  if (!current) {
    await refreshQueueStatus();
    return;
  }
  if (operationId && current.operationId !== operationId) {
    await refreshQueueStatus();
    return;
  }
  await cachePendingCanvasWrite({
    ...current,
    conflict: true,
    updatedAt: Date.now(),
  });
  await refreshQueueStatus();
}

export async function clearCanvasWriteConflict(key: string): Promise<void> {
  const current = await readPendingCanvasWrite(key);
  if (!current) {
    await refreshQueueStatus();
    return;
  }
  await deletePendingCanvasWrite(key);
}

export function subscribeCanvasWriteSynced(
  listener: CanvasWriteSyncedListener,
): () => void {
  syncedListeners.add(listener);
  return () => syncedListeners.delete(listener);
}

function isConflictError(error: unknown): boolean {
  return (
    (error instanceof ApiError && error.status === 409) ||
    (typeof error === "object" &&
      error !== null &&
      (error as { status?: number }).status === 409)
  );
}

/**
 * Flush pending layout writes serially in enqueue order.
 * A write is cleared only after server acknowledgement; HTTP 409 resolves as an
 * already-applied replay when remote equals the payload, otherwise the local
 * draft stays queued as a conflict for the existing reload action.
 */
export function flushPendingCanvasWrites(
  options: {
    write?: typeof writeCanvasLayout;
    read?: typeof readCanvasLayout;
  } = {},
): Promise<FlushResult[]> {
  if (activeFlush) return activeFlush;
  const write = options.write ?? writeCanvasLayout;
  const read = options.read ?? readCanvasLayout;
  activeFlush = (async () => {
    const results: FlushResult[] = [];
    const records = (await readAllPendingCanvasWrites()).sort(
      (a, b) => a.updatedAt - b.updatedAt || a.key.localeCompare(b.key),
    );
    for (const record of records) {
      if (record.conflict) {
        results.push({ key: record.key, status: "conflict" });
        continue;
      }
      const sent = record.layout;
      try {
        const stored = await write(
          record.workspaceId,
          record.chatId,
          record.kind,
          record.baseRevision,
          sent,
        );
        await acknowledgeCanvasWrite(
          record.key,
          record.operationId,
          sent,
          stored.revision,
        );
        syncedListeners.forEach((listener) => listener(record, stored));
        results.push({ key: record.key, status: "synced", revision: stored.revision });
      } catch (error) {
        if (isConflictError(error)) {
          let alreadyApplied = false;
          try {
            const remote = await read(
              record.workspaceId,
              record.chatId,
              record.kind,
            );
            if (
              remote.layout &&
              canvasLayoutSignature(remote.layout) === canvasLayoutSignature(sent)
            ) {
              await acknowledgeCanvasWrite(
                record.key,
                record.operationId,
                sent,
                remote.revision,
              );
              syncedListeners.forEach((listener) => listener(record, remote));
              results.push({
                key: record.key,
                status: "synced",
                revision: remote.revision,
              });
              alreadyApplied = true;
            }
          } catch {
            // The server revision could not be read; keep the conflict below.
          }
          if (alreadyApplied) continue;
          await markCanvasWriteConflict(record.key, record.operationId);
          results.push({ key: record.key, status: "conflict" });
        } else {
          results.push({ key: record.key, status: "error", error });
        }
      }
    }
    await refreshQueueStatus();
    return results;
  })().finally(() => {
    activeFlush = null;
  });
  return activeFlush;
}

export async function refreshPendingCanvasWriteStatus(): Promise<PendingCanvasWrite[]> {
  return refreshQueueStatus();
}

export function __resetSyncQueueForTests(): void {
  activeFlush = null;
  syncedListeners.clear();
}
