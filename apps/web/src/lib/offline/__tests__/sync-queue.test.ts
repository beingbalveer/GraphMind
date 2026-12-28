import "fake-indexeddb/auto";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import type { CanvasLayout } from "@/lib/canvas/types";
import { ApiError } from "@/lib/apiClient";
import { __resetOfflineStorageForTests } from "../db";
import {
  acknowledgeCanvasWrite,
  canvasWriteStorageKey,
  clearCanvasWriteConflict,
  confirmCanvasWriteAcknowledged,
  discardPendingCanvasWrite,
  enqueueCanvasWrite,
  flushPendingCanvasWrites,
  getPendingCanvasWrite,
  listPendingCanvasWrites,
  subscribeCanvasWriteSynced,
  __resetSyncQueueForTests,
} from "../syncQueue";
import { getOfflineStatus, resetOfflineStatusForTests } from "../status";

const layout = (x: number): CanvasLayout => ({
  version: "spine-v1",
  topologyKey: "topology",
  viewport: { x, y: 0, zoom: 1 },
  positions: { a: { x, y: x + 1 } },
  collapsedNodeIds: [],
  focusMode: false,
  focusNodeId: null,
});

const writeResult = (value: CanvasLayout, revision = 1) => ({
  layout: value,
  revision,
});

beforeEach(async () => {
  await __resetOfflineStorageForTests();
  resetOfflineStatusForTests();
  __resetSyncQueueForTests();
});

afterEach(async () => {
  await __resetOfflineStorageForTests();
  resetOfflineStatusForTests();
  __resetSyncQueueForTests();
});

describe("conflict-safe offline canvas write queue", () => {
  it("coalesces the latest layout per canvas while preserving base revision and operation id", async () => {
    const first = await enqueueCanvasWrite({
      workspaceId: "w1",
      chatId: "chat1",
      kind: "conversation",
      layout: layout(1),
      baseRevision: 3,
      operationId: "op-1",
      now: 10,
    });
    expect(first.baseRevision).toBe(3);
    expect(first.operationId).toBe("op-1");
    const second = await enqueueCanvasWrite({
      workspaceId: "w1",
      chatId: "chat2",
      kind: "conversation",
      layout: layout(2),
      baseRevision: 0,
      now: 11,
    });
    const coalesced = await enqueueCanvasWrite({
      workspaceId: "w1",
      chatId: "chat1",
      kind: "conversation",
      layout: layout(9),
      baseRevision: 99,
      now: 12,
    });
    expect(coalesced.layout).toEqual(layout(9));
    expect(coalesced.baseRevision).toBe(3);
    expect(coalesced.operationId).toBe("op-1");
    expect(await listPendingCanvasWrites()).toHaveLength(2);
    expect(await getPendingCanvasWrite(canvasWriteStorageKey("w1", "chat1", "conversation"))).toEqual(
      coalesced,
    );
    expect(second.baseRevision).toBe(0);
    expect(getOfflineStatus().pendingWrites).toBe(2);
  });

  it("flushes writes serially and clears each record only after acknowledgement", async () => {
    await enqueueCanvasWrite({
      workspaceId: "w1",
      chatId: "a",
      kind: "conversation",
      layout: layout(1),
      baseRevision: 0,
      operationId: "op-a",
      now: 1,
    });
    await enqueueCanvasWrite({
      workspaceId: "w1",
      chatId: "b",
      kind: "conversation",
      layout: layout(2),
      baseRevision: 4,
      operationId: "op-b",
      now: 2,
    });
    let resolveFirst!: (value: { layout: CanvasLayout; revision: number }) => void;
    const write = vi
      .fn()
      .mockImplementationOnce(
        () => new Promise<{ layout: CanvasLayout; revision: number }>((resolve) => {
          resolveFirst = resolve;
        }),
      )
      .mockResolvedValueOnce(writeResult(layout(2), 5));
    const flush = flushPendingCanvasWrites({ write });
    await vi.waitFor(() => expect(write).toHaveBeenCalledTimes(1));
    expect(write).toHaveBeenCalledWith("w1", "a", "conversation", 0, layout(1));
    // Second write must wait for the first acknowledgement.
    expect(write).toHaveBeenCalledTimes(1);
    expect(await listPendingCanvasWrites()).toHaveLength(2);

    resolveFirst(writeResult(layout(1), 1));
    const results = await flush;
    expect(results.map((result) => result.status)).toEqual(["synced", "synced"]);
    expect(write).toHaveBeenCalledTimes(2);
    expect(write).toHaveBeenNthCalledWith(2, "w1", "b", "conversation", 4, layout(2));
    expect(await listPendingCanvasWrites()).toEqual([]);
    expect(getOfflineStatus().pendingWrites).toBe(0);
    expect(getOfflineStatus().conflict).toBe(false);
  });

  it("keeps newer coalesced edits and rebases them after an in-flight ack", async () => {
    await enqueueCanvasWrite({
      workspaceId: "w1",
      chatId: "chat1",
      kind: "conversation",
      layout: layout(1),
      baseRevision: 0,
      operationId: "op-1",
      now: 1,
    });
    let resolveFirst!: (value: { layout: CanvasLayout; revision: number }) => void;
    const write = vi
      .fn()
      .mockImplementationOnce(
        () => new Promise<{ layout: CanvasLayout; revision: number }>((resolve) => {
          resolveFirst = resolve;
        }),
      )
      .mockResolvedValueOnce(writeResult(layout(9), 2));
    const synced = vi.fn();
    const unsubscribe = subscribeCanvasWriteSynced(synced);
    const flush = flushPendingCanvasWrites({ write });
    await vi.waitFor(() => expect(write).toHaveBeenCalledTimes(1));

    const newer = await enqueueCanvasWrite({
      workspaceId: "w1",
      chatId: "chat1",
      kind: "conversation",
      layout: layout(9),
      baseRevision: 0,
      now: 2,
    });
    expect(newer.operationId).toBe("op-1");
    resolveFirst(writeResult(layout(1), 1));
    await flush;
    unsubscribe();

    const remaining = await getPendingCanvasWrite(
      canvasWriteStorageKey("w1", "chat1", "conversation"),
    );
    expect(remaining?.layout).toEqual(layout(9));
    expect(remaining?.baseRevision).toBe(1);
    expect(synced).toHaveBeenCalledTimes(1);

    const secondFlush = await flushPendingCanvasWrites({ write });
    expect(secondFlush).toEqual([
      {
        key: canvasWriteStorageKey("w1", "chat1", "conversation"),
        status: "synced",
        revision: 2,
      },
    ]);
    expect(write).toHaveBeenCalledTimes(2);
    expect(write).toHaveBeenNthCalledWith(2, "w1", "chat1", "conversation", 1, layout(9));
    expect(await listPendingCanvasWrites()).toEqual([]);
  });

  it("retries an ambiguous network failure with the same base revision and operation id", async () => {
    await enqueueCanvasWrite({
      workspaceId: "w1",
      chatId: "chat1",
      kind: "conversation",
      layout: layout(1),
      baseRevision: 2,
      operationId: "op-retry",
      now: 1,
    });
    const write = vi
      .fn()
      .mockRejectedValueOnce(new TypeError("Failed to fetch"))
      .mockResolvedValueOnce(writeResult(layout(1), 3));
    const first = await flushPendingCanvasWrites({ write });
    expect(first[0].status).toBe("error");
    const pending = await getPendingCanvasWrite(
      canvasWriteStorageKey("w1", "chat1", "conversation"),
    );
    expect(pending).toMatchObject({ baseRevision: 2, operationId: "op-retry", conflict: false });
    expect(getOfflineStatus().pendingWrites).toBe(1);

    const second = await flushPendingCanvasWrites({ write });
    expect(second[0].status).toBe("synced");
    expect(write).toHaveBeenNthCalledWith(1, "w1", "chat1", "conversation", 2, layout(1));
    expect(write).toHaveBeenNthCalledWith(2, "w1", "chat1", "conversation", 2, layout(1));
    expect(await listPendingCanvasWrites()).toEqual([]);
  });

  it("treats a 409 matching the queued payload as an already-applied replay", async () => {
    await enqueueCanvasWrite({
      workspaceId: "w1",
      chatId: "chat1",
      kind: "conversation",
      layout: layout(1),
      baseRevision: 0,
      operationId: "op-idempotent",
      now: 1,
    });
    const write = vi.fn().mockRejectedValueOnce(new ApiError(409, "changed"));
    const read = vi.fn().mockResolvedValueOnce(writeResult(layout(1), 5));
    const results = await flushPendingCanvasWrites({ write, read });
    expect(results).toEqual([
      {
        key: canvasWriteStorageKey("w1", "chat1", "conversation"),
        status: "synced",
        revision: 5,
      },
    ]);
    expect(await listPendingCanvasWrites()).toEqual([]);
    expect(getOfflineStatus().conflict).toBe(false);
  });

  it("preserves the local draft and pauses a real 409 conflict until reload", async () => {
    const key = canvasWriteStorageKey("w1", "chat1", "conversation");
    await enqueueCanvasWrite({
      workspaceId: "w1",
      chatId: "chat1",
      kind: "conversation",
      layout: layout(1),
      baseRevision: 0,
      operationId: "op-conflict",
      now: 1,
    });
    const write = vi.fn().mockRejectedValueOnce(new ApiError(409, "changed"));
    const read = vi.fn().mockResolvedValueOnce(writeResult(layout(55), 4));
    const results = await flushPendingCanvasWrites({ write, read });
    expect(results).toEqual([{ key, status: "conflict" }]);
    const pending = await getPendingCanvasWrite(key);
    expect(pending?.conflict).toBe(true);
    expect(pending?.layout).toEqual(layout(1));
    expect(getOfflineStatus().conflict).toBe(true);
    expect(getOfflineStatus().pendingWrites).toBe(1);

    // Auto-flush never overwrites the newer remote layout.
    const second = await flushPendingCanvasWrites({ write, read });
    expect(second).toEqual([{ key, status: "conflict" }]);
    expect(write).toHaveBeenCalledTimes(1);
    expect((await getPendingCanvasWrite(key))?.layout).toEqual(layout(1));

    await discardPendingCanvasWrite(key);
    expect(await getPendingCanvasWrite(key)).toBeNull();
    expect(getOfflineStatus().conflict).toBe(false);
  });

  it("acknowledges only the matching operation and clears conflict explicitly", async () => {
    const key = canvasWriteStorageKey("w1", "chat1", "conversation");
    await enqueueCanvasWrite({
      workspaceId: "w1",
      chatId: "chat1",
      kind: "conversation",
      layout: layout(1),
      baseRevision: 0,
      operationId: "op-a",
      now: 1,
    });
    await acknowledgeCanvasWrite(key, "other-op", layout(1), 1);
    expect(await getPendingCanvasWrite(key)).not.toBeNull();
    await acknowledgeCanvasWrite(key, "op-a", layout(1), 1);
    expect(await getPendingCanvasWrite(key)).toBeNull();

    await enqueueCanvasWrite({
      workspaceId: "w1",
      chatId: "chat1",
      kind: "conversation",
      layout: layout(2),
      baseRevision: 1,
      operationId: "op-b",
      now: 2,
    });
    await clearCanvasWriteConflict(key);
    expect(await getPendingCanvasWrite(key)).toBeNull();
  });

  it("drops an older queued payload when a newer direct save is acknowledged", async () => {
    const key = canvasWriteStorageKey("w1", "chat1", "conversation");
    await enqueueCanvasWrite({
      workspaceId: "w1",
      chatId: "chat1",
      kind: "conversation",
      layout: layout(1),
      baseRevision: 0,
      operationId: "op-old",
      now: 100,
    });
    await confirmCanvasWriteAcknowledged(key, layout(2), 5, 200);
    expect(await getPendingCanvasWrite(key)).toBeNull();
    expect(getOfflineStatus().pendingWrites).toBe(0);
  });

  it("keeps and rebases a payload queued after the acknowledged direct save started", async () => {
    const key = canvasWriteStorageKey("w1", "chat1", "conversation");
    await enqueueCanvasWrite({
      workspaceId: "w1",
      chatId: "chat1",
      kind: "conversation",
      layout: layout(3),
      baseRevision: 0,
      operationId: "op-new",
      now: 300,
    });
    await confirmCanvasWriteAcknowledged(key, layout(2), 5, 200);
    const remaining = await getPendingCanvasWrite(key);
    expect(remaining?.layout).toEqual(layout(3));
    expect(remaining?.baseRevision).toBe(5);
    expect(remaining?.operationId).toBe("op-new");
  });
});
