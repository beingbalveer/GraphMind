import "fake-indexeddb/auto";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { __resetOfflineStorageForTests } from "../db";
import {
  cacheGraphSnapshot,
  cachePendingCanvasWrite,
  cacheWorkspaceChats,
  cacheWorkspaceMetadata,
  clearOfflineCache,
  graphSnapshotKey,
  listCachedWorkspaces,
  readAllPendingCanvasWrites,
  readCachedGraphSnapshot,
  readCachedWorkspace,
  readCachedWorkspaceChats,
} from "../graphCache";
import { resetOfflineStatusForTests, getOfflineStatus, setQueueStatus } from "../status";
import type { GraphSnapshotResponse, WorkspaceItem } from "@/lib/workspaceApi";

const workspace: WorkspaceItem = {
  id: "w1",
  name: "Cached workspace",
  viewportX: 0,
  viewportY: 0,
  zoom: 1,
  nodeCount: 1,
  createdAt: "2026-12-15T00:00:00Z",
  updatedAt: "2026-12-15T00:00:00Z",
};

const snapshot: GraphSnapshotResponse = {
  workspace,
  nodes: [
    {
      id: "n1",
      workspaceId: "w1",
      parentId: null,
      role: "user",
      content: "Cached question",
      positionX: 0,
      positionY: 0,
      metadata: {},
      createdAt: "2026-12-15T00:00:00Z",
      updatedAt: "2026-12-15T00:00:00Z",
    },
  ],
  edges: [],
  rootNodeId: "n1",
  activeNodeId: "n1",
};

beforeEach(async () => {
  await __resetOfflineStorageForTests();
  resetOfflineStatusForTests();
});

afterEach(async () => {
  vi.unstubAllGlobals();
  await __resetOfflineStorageForTests();
  resetOfflineStatusForTests();
});

describe("offline graph cache", () => {
  it("stores and reads graph snapshots scoped per workspace and chat", async () => {
    await cacheGraphSnapshot("w1", "chat1", snapshot);
    await cacheGraphSnapshot("w1", "chat2", {
      ...snapshot,
      nodes: [{ ...snapshot.nodes[0], id: "n2", content: "Second chat" }],
      rootNodeId: "n2",
    });
    await cacheGraphSnapshot("w2", "chat1", {
      ...snapshot,
      workspace: { ...workspace, id: "w2" },
    });
    expect(graphSnapshotKey("w1", "chat1")).toBe("w1:chat1");
    expect(graphSnapshotKey("w1")).toBe("w1:*");
    expect(await readCachedGraphSnapshot("w1", "chat1")).toEqual(snapshot);
    expect((await readCachedGraphSnapshot("w1", "chat2"))?.nodes[0].content).toBe("Second chat");
    expect((await readCachedGraphSnapshot("w2", "chat1"))?.workspace.id).toBe("w2");
    expect(await readCachedGraphSnapshot("w1", "missing")).toBeNull();
    expect(await readCachedGraphSnapshot("w3", "chat1")).toBeNull();
  });

  it("caches workspace metadata and chat lists, then updates chats in place", async () => {
    await cacheWorkspaceMetadata("w1", workspace);
    expect(await readCachedWorkspace("w1")).toEqual(workspace);
    expect(await readCachedWorkspaceChats("w1")).toBeNull();
    await cacheWorkspaceChats("w1", [
      {
        id: "chat1",
        workspaceId: "w1",
        title: "Chat",
        nodeCount: 1,
        createdAt: "2026-12-15T00:00:00Z",
        updatedAt: "2026-12-15T00:00:00Z",
      },
    ]);
    expect(await readCachedWorkspace("w1")).toEqual(workspace);
    expect((await readCachedWorkspaceChats("w1"))?.map((chat) => chat.id)).toEqual(["chat1"]);
    expect((await listCachedWorkspaces()).map((item) => item.id)).toEqual(["w1"]);
    await cacheGraphSnapshot("w1", "chat1", snapshot);
    expect(await readCachedWorkspaceChats("w1")).toHaveLength(1);
  });

  it("clears cached data, drafts, and queue status on logout", async () => {
    await cacheGraphSnapshot("w1", "chat1", snapshot);
    await cacheWorkspaceMetadata("w1", workspace);
    localStorage.setItem(
      `graphmind:canvas-draft:${JSON.stringify(["w1", "chat1", "conversation"])}`,
      JSON.stringify({
        revision: 0,
        layout: {
          version: "spine-v1",
          positions: {},
          viewport: null,
          topologyKey: "a",
          collapsedNodeIds: [],
          focusMode: false,
          focusNodeId: null,
        },
      }),
    );
    await cachePendingCanvasWrite({
      key: "pending",
      workspaceId: "w1",
      chatId: "chat1",
      kind: "conversation",
      layout: {
        version: "spine-v1",
        positions: {},
        viewport: null,
        topologyKey: "a",
        collapsedNodeIds: [],
        focusMode: false,
        focusNodeId: null,
      },
      baseRevision: 0,
      operationId: "op",
      updatedAt: 1,
      conflict: false,
    });
    setQueueStatus(1, false);
    await clearOfflineCache();
    expect(await readCachedGraphSnapshot("w1", "chat1")).toBeNull();
    expect(await readCachedWorkspace("w1")).toBeNull();
    expect(await readAllPendingCanvasWrites()).toEqual([]);
    expect(localStorage.getItem(`graphmind:canvas-draft:${JSON.stringify(["w1", "chat1", "conversation"])}`)).toBeNull();
    expect(getOfflineStatus().pendingWrites).toBe(0);
  });

  it("falls back to in-memory storage when IndexedDB is unavailable", async () => {
    await __resetOfflineStorageForTests();
    vi.stubGlobal("indexedDB", undefined);
    await cacheGraphSnapshot("w-fallback", "chat1", snapshot);
    expect((await readCachedGraphSnapshot("w-fallback", "chat1"))?.nodes[0].content).toBe(
      "Cached question",
    );
    expect(getOfflineStatus().storageAvailable).toBe(false);
    await cacheWorkspaceMetadata("w-fallback", workspace);
    expect((await readCachedWorkspace("w-fallback"))?.id).toBe("w1");
    await clearOfflineCache();
    expect(await readCachedGraphSnapshot("w-fallback", "chat1")).toBeNull();
  });

  it("falls back to memory when a Dexie operation fails", async () => {
    const { getGraphSnapshotRecord } = await import("../db");
    await cacheGraphSnapshot("w-fail", "chat1", snapshot);
    expect(await readCachedGraphSnapshot("w-fail", "chat1")).not.toBeNull();
    // Simulate a failing IndexedDB call by breaking the global factory.
    const original = globalThis.indexedDB;
    try {
      Object.defineProperty(globalThis, "indexedDB", {
        configurable: true,
        get() {
          throw new Error("blocked");
        },
      });
      await expect(getGraphSnapshotRecord("missing")).resolves.toBeNull();
      expect(getOfflineStatus().storageAvailable).toBe(false);
    } finally {
      Object.defineProperty(globalThis, "indexedDB", {
        configurable: true,
        value: original,
      });
    }
  });
});
