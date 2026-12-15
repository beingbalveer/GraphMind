import "fake-indexeddb/auto";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

const apiFetchMock = vi.hoisted(() => vi.fn());
vi.mock("@/lib/apiClient", () => ({ apiFetch: apiFetchMock }));

import {
  fetchGraphSnapshot,
  fetchWorkspace,
  fetchWorkspaceChats,
  type GraphSnapshotResponse,
  type WorkspaceItem,
} from "@/lib/workspaceApi";
import { __resetOfflineStorageForTests } from "../db";
import { clearOfflineCache } from "../graphCache";
import { getOfflineStatus, resetOfflineStatusForTests } from "../status";

const workspace: WorkspaceItem = {
  id: "w1",
  name: "Offline workspace",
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
      content: "Persisted offline answer",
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
  apiFetchMock.mockReset();
  await __resetOfflineStorageForTests();
  resetOfflineStatusForTests();
});

afterEach(async () => {
  await __resetOfflineStorageForTests();
  resetOfflineStatusForTests();
});

describe("workspaceApi offline fallback", () => {
  it("caches a fetched graph and serves it read-only on network failure", async () => {
    apiFetchMock.mockResolvedValueOnce(snapshot);
    expect(await fetchGraphSnapshot("w1", "chat1")).toEqual(snapshot);
    expect(apiFetchMock).toHaveBeenCalledWith("/workspaces/w1/graph?root_id=chat1");
    expect(getOfflineStatus().fromCache).toBe(false);

    apiFetchMock.mockRejectedValueOnce(new TypeError("Failed to fetch"));
    const cached = await fetchGraphSnapshot("w1", "chat1");
    expect(cached).toEqual(snapshot);
    expect(getOfflineStatus().fromCache).toBe(true);

    // A different workspace/chat never receives another workspace's cached graph.
    apiFetchMock.mockRejectedValueOnce(new TypeError("Failed to fetch"));
    expect(await fetchGraphSnapshot("w2", "chat1")).toBeNull();
    apiFetchMock.mockRejectedValueOnce(new TypeError("Failed to fetch"));
    expect(await fetchGraphSnapshot("w1", "chat2")).toBeNull();

    apiFetchMock.mockResolvedValueOnce({ ...snapshot, nodes: [] });
    await fetchGraphSnapshot("w1", "chat1");
    expect(getOfflineStatus().fromCache).toBe(false);
  });

  it("falls back to cached workspace metadata, chat list, and workspace list", async () => {
    apiFetchMock.mockResolvedValueOnce(workspace);
    expect(await fetchWorkspace("w1")).toEqual(workspace);
    apiFetchMock.mockResolvedValueOnce({
      workspaceId: "w1",
      chats: [
        {
          id: "chat1",
          workspaceId: "w1",
          title: "Offline chat",
          nodeCount: 1,
          createdAt: "2026-12-15T00:00:00Z",
          updatedAt: "2026-12-15T00:00:00Z",
        },
      ],
      total: 1,
    });
    expect((await fetchWorkspaceChats("w1")).map((chat) => chat.id)).toEqual(["chat1"]);

    apiFetchMock.mockRejectedValueOnce(new TypeError("Failed to fetch"));
    expect(await fetchWorkspace("w1")).toEqual(workspace);
    expect(getOfflineStatus().fromCache).toBe(true);
    apiFetchMock.mockRejectedValueOnce(new TypeError("Failed to fetch"));
    expect((await fetchWorkspaceChats("w1")).map((chat) => chat.title)).toEqual(["Offline chat"]);

    apiFetchMock.mockRejectedValueOnce(new TypeError("Failed to fetch"));
    expect(await fetchWorkspace("w2")).toBeNull();
    apiFetchMock.mockRejectedValueOnce(new TypeError("Failed to fetch"));
    expect(await fetchWorkspaceChats("w2")).toEqual([]);
  });

  it("clears cached workspace data on logout", async () => {
    apiFetchMock.mockResolvedValueOnce(snapshot);
    await fetchGraphSnapshot("w1", "chat1");
    await clearOfflineCache();
    apiFetchMock.mockRejectedValueOnce(new TypeError("Failed to fetch"));
    expect(await fetchGraphSnapshot("w1", "chat1")).toBeNull();
  });
});
