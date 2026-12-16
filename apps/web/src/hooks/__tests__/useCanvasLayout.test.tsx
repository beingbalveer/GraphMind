import { act, renderHook, waitFor } from "@testing-library/react";
import { vi, it, expect, beforeEach } from "vitest";
import { readCanvasLayout, writeCanvasLayout } from "@/lib/canvasApi";
import { ApiError } from "@/lib/apiClient";
import { useCanvasLayout } from "@/hooks/useCanvasLayout";
import {
  flushPendingCanvasWrites,
  getPendingCanvasWrite,
  __resetSyncQueueForTests,
} from "@/lib/offline/syncQueue";
import { __resetOfflineStorageForTests } from "@/lib/offline/db";
import { resetOfflineStatusForTests } from "@/lib/offline/status";
import type { CanvasLayout } from "@/lib/canvas/types";

vi.mock("@/lib/canvasApi", () => ({ readCanvasLayout: vi.fn(), writeCanvasLayout: vi.fn() }));
const next: CanvasLayout = { version: "spine-v1", topologyKey: "a",
  viewport: null, positions: { a: { x: 20, y: 30 } },
  collapsedNodeIds: [], focusMode: false, focusNodeId: null };
let workspaceId = "w";
let testId = 0;
beforeEach(async () => {
  await __resetOfflineStorageForTests();
  resetOfflineStatusForTests();
  __resetSyncQueueForTests();
  workspaceId = `w-${++testId}`;
  const cached = new Map<string, string>();
  vi.stubGlobal("localStorage", { getItem: (key: string) => cached.get(key) ?? null,
    setItem: (key: string, value: string) => cached.set(key, value),
    removeItem: (key: string) => cached.delete(key) });
  vi.mocked(readCanvasLayout).mockReset().mockResolvedValue({ layout: null, revision: 0 });
  vi.mocked(writeCanvasLayout).mockReset();
});

it("flushes a pending move when the canvas unmounts", async () => {
  vi.mocked(writeCanvasLayout).mockResolvedValue({ layout: next, revision: 1 });
  const { result, unmount } = renderHook(() => useCanvasLayout(workspaceId, "c", "conversation"));
  await waitFor(() => expect(result.current.ready).toBe(true));
  act(() => result.current.setLayout(next));
  unmount();
  await waitFor(() => expect(writeCanvasLayout).toHaveBeenCalledWith(workspaceId, "c", "conversation", 0, next));
});

it("saves the latest queued move after an in-flight save even after unmount", async () => {
  let resolve!: (value: { layout: CanvasLayout; revision: number }) => void;
  vi.mocked(writeCanvasLayout).mockImplementationOnce(() => new Promise(r => { resolve = r; }));
  const { result, unmount } = renderHook(() => useCanvasLayout(workspaceId, "c", "conversation"));
  await waitFor(() => expect(result.current.ready).toBe(true));
  act(() => result.current.setLayout(next));
  await waitFor(() => expect(writeCanvasLayout).toHaveBeenCalledTimes(1));
  const newer = { ...next, positions: { a: { x: 90, y: 80 } } };
  act(() => result.current.setLayout(newer));
  unmount();
  vi.mocked(writeCanvasLayout).mockResolvedValueOnce({ layout: newer, revision: 2 });
  await act(async () => { resolve({ layout: next, revision: 1 }); });
  await waitFor(() => expect(writeCanvasLayout).toHaveBeenLastCalledWith(workspaceId, "c", "conversation", 1, newer));
});

it("recovers the latest offline draft after remount without losing its base revision", async () => {
  vi.mocked(writeCanvasLayout).mockRejectedValue(new Error("offline"));
  const first = renderHook(() => useCanvasLayout(workspaceId, "c", "conversation"));
  await waitFor(() => expect(first.result.current.ready).toBe(true));
  act(() => first.result.current.setLayout(next));
  first.unmount();
  await waitFor(() => expect(writeCanvasLayout).toHaveBeenCalled());
  const second = renderHook(() => useCanvasLayout(workspaceId, "c", "conversation"));
  await waitFor(() => expect(second.result.current.ready).toBe(true));
  expect(second.result.current.layout).toEqual(next);
});

it("does not turn a recovered conflict into permission to overwrite on the next visit", async () => {
  localStorage.setItem(`graphmind:canvas-draft:${JSON.stringify([workspaceId, "c", "conversation"])}`,
    JSON.stringify({ layout: next, revision: 0 }));
  const remote = { ...next, positions: { a: { x: 200, y: 300 } } };
  vi.mocked(readCanvasLayout).mockResolvedValue({ layout: remote, revision: 2 });
  const first = renderHook(() => useCanvasLayout(workspaceId, "c", "conversation"));
  await waitFor(() => expect(first.result.current.conflict).toBe(true));
  first.unmount();
  const second = renderHook(() => useCanvasLayout(workspaceId, "c", "conversation"));
  await waitFor(() => expect(second.result.current.conflict).toBe(true));
  expect(second.result.current.layout).toEqual(next);
  expect(writeCanvasLayout).not.toHaveBeenCalled();
});

it("keeps the new draft when save fails and retries the same revision", async () => {
  const { result } = renderHook(() => useCanvasLayout(workspaceId, "c", "conversation"));
  await waitFor(() => expect(result.current.ready).toBe(true));
  vi.mocked(writeCanvasLayout).mockRejectedValueOnce(new Error("offline"));
  act(() => result.current.setLayout(next));
  await waitFor(() => expect(result.current.saveState).toBe("error"));
  expect(result.current.layout).toEqual(next);
  expect(writeCanvasLayout).toHaveBeenCalledWith(workspaceId, "c", "conversation", 0, next);
  vi.mocked(writeCanvasLayout).mockResolvedValueOnce({ layout: next, revision: 1 });
  act(() => result.current.retrySave());
  await waitFor(() => expect(result.current.saveState).toBe("saved"));
});

it("does not save before hydration or after a failed read", async () => {
  vi.mocked(readCanvasLayout).mockRejectedValueOnce(new Error("offline"));
  const { result } = renderHook(() => useCanvasLayout(workspaceId, "c", "conversation"));
  act(() => result.current.setLayout(next));
  await waitFor(() => expect(result.current.loadError).toBeTruthy());
  expect(writeCanvasLayout).not.toHaveBeenCalled();
  expect(result.current.ready).toBe(false);
  await act(async () => { await result.current.reload(); });
  await waitFor(() => expect(result.current.ready).toBe(true));
  expect(result.current.layout).toBeNull();
});

it("keeps a conflicting draft until explicitly reloading the latest layout", async () => {
  const latest = { ...next, positions: { a: { x: 90, y: 80 } } };
  const { result } = renderHook(() => useCanvasLayout(workspaceId, "c", "conversation"));
  await waitFor(() => expect(result.current.ready).toBe(true));
  vi.mocked(writeCanvasLayout).mockRejectedValueOnce(new ApiError(409, "changed"));
  vi.mocked(readCanvasLayout).mockResolvedValue({ layout: latest, revision: 2 });
  act(() => result.current.setLayout(next));
  await waitFor(() => expect(result.current.conflict).toBe(true));
  expect(result.current.layout).toEqual(next);
  act(() => result.current.retrySave());
  expect(writeCanvasLayout).toHaveBeenCalledTimes(1);
  await act(async () => { await result.current.reload(); });
  await waitFor(() => expect(result.current.layout).toEqual(latest));
  expect(writeCanvasLayout).toHaveBeenCalledTimes(1);
});

it("serializes saves and uses the acknowledged revision for newer moves", async () => {
  let resolve!: (value: { layout: CanvasLayout; revision: number }) => void;
  vi.mocked(writeCanvasLayout).mockImplementationOnce(() => new Promise(r => { resolve = r; }));
  const { result } = renderHook(() => useCanvasLayout(workspaceId, "c", "conversation"));
  await waitFor(() => expect(result.current.ready).toBe(true));
  act(() => result.current.setLayout(next));
  await waitFor(() => expect(writeCanvasLayout).toHaveBeenCalledTimes(1));
  const newer = { ...next, viewport: { x: 4, y: 5, zoom: 1 } };
  act(() => result.current.setLayout(newer));
  vi.mocked(writeCanvasLayout).mockResolvedValueOnce({ layout: newer, revision: 2 });
  act(() => resolve({ layout: next, revision: 1 }));
  await waitFor(() => expect(result.current.saveState).toBe("saved"));
  expect(writeCanvasLayout).toHaveBeenLastCalledWith(workspaceId, "c", "conversation", 1, newer);
});

it("ignores an older layout format while retaining its write revision", async () => {
  vi.mocked(readCanvasLayout).mockResolvedValueOnce({ layout: { ...next, version: "old" } as unknown as CanvasLayout, revision: 3 });
  vi.mocked(writeCanvasLayout).mockResolvedValueOnce({ layout: next, revision: 4 });
  const { result } = renderHook(() => useCanvasLayout(workspaceId, "c", "conversation"));
  await waitFor(() => expect(result.current.ready).toBe(true));
  expect(result.current.layout).toBeNull();
  act(() => result.current.setLayout(next));
  await waitFor(() => expect(result.current.saveState).toBe("saved"));
  expect(writeCanvasLayout).toHaveBeenCalledWith(workspaceId, "c", "conversation", 3, next);
});

it("queues a failed layout save offline and clears it after the acknowledged retry", async () => {
  const key = JSON.stringify([workspaceId, "c", "conversation"]);
  vi.mocked(writeCanvasLayout).mockRejectedValueOnce(new TypeError("Failed to fetch"));
  const { result } = renderHook(() => useCanvasLayout(workspaceId, "c", "conversation"));
  await waitFor(() => expect(result.current.ready).toBe(true));
  act(() => result.current.setLayout(next));
  await waitFor(() => expect(result.current.saveState).toBe("error"));
  await waitFor(async () => {
    expect(await getPendingCanvasWrite(key)).not.toBeNull();
  });
  const queued = await getPendingCanvasWrite(key);
  expect(queued).toMatchObject({ baseRevision: 0, layout: next, conflict: false });

  vi.mocked(writeCanvasLayout).mockResolvedValueOnce({ layout: next, revision: 1 });
  act(() => result.current.retrySave());
  await waitFor(() => expect(result.current.saveState).toBe("saved"));
  await waitFor(async () => {
    expect(await getPendingCanvasWrite(key)).toBeNull();
  });
  expect(result.current.layout).toEqual(next);
});

it("keeps the local draft and conflict state when the server rejects with 409", async () => {
  const key = JSON.stringify([workspaceId, "c", "conversation"]);
  const remote = { ...next, positions: { a: { x: 400, y: 500 } } };
  vi.mocked(writeCanvasLayout).mockRejectedValueOnce(new ApiError(409, "changed"));
  vi.mocked(readCanvasLayout).mockResolvedValueOnce({ layout: remote, revision: 2 });
  const { result } = renderHook(() => useCanvasLayout(workspaceId, "c", "conversation"));
  await waitFor(() => expect(result.current.ready).toBe(true));
  act(() => result.current.setLayout(next));
  await waitFor(() => expect(result.current.conflict).toBe(true));
  expect(result.current.layout).toEqual(next);
  expect(await getPendingCanvasWrite(key)).toBeNull();
  act(() => result.current.retrySave());
  expect(writeCanvasLayout).toHaveBeenCalledTimes(1);
});

it("coalesces later edits after a failed save so reconnect flushes the newest layout", async () => {
  const key = JSON.stringify([workspaceId, "c", "conversation"]);
  vi.mocked(writeCanvasLayout).mockRejectedValueOnce(new TypeError("Failed to fetch"));
  const { result, unmount } = renderHook(() => useCanvasLayout(workspaceId, "c", "conversation"));
  await waitFor(() => expect(result.current.ready).toBe(true));
  act(() => result.current.setLayout(next));
  await waitFor(() => expect(result.current.saveState).toBe("error"));
  const newer = { ...next, positions: { a: { x: 80, y: 90 } } };
  act(() => result.current.setLayout(newer));
  await waitFor(async () => {
    expect((await getPendingCanvasWrite(key))?.layout).toEqual(newer);
  });
  const queued = await getPendingCanvasWrite(key);
  expect(queued).toMatchObject({ baseRevision: 0, layout: newer, conflict: false });
  unmount();

  const flushWrite = vi.fn().mockResolvedValue({ layout: newer, revision: 1 });
  const results = await flushPendingCanvasWrites({ write: flushWrite });
  expect(results).toEqual([{ key, status: "synced", revision: 1 }]);
  expect(flushWrite).toHaveBeenCalledTimes(1);
  expect(flushWrite).toHaveBeenCalledWith(workspaceId, "c", "conversation", 0, newer);
  expect(await getPendingCanvasWrite(key)).toBeNull();
});

it("retry after offline edits sends the newest layout without replaying a stale queued write", async () => {
  const key = JSON.stringify([workspaceId, "c", "conversation"]);
  vi.mocked(writeCanvasLayout).mockRejectedValueOnce(new TypeError("Failed to fetch"));
  const { result } = renderHook(() => useCanvasLayout(workspaceId, "c", "conversation"));
  await waitFor(() => expect(result.current.ready).toBe(true));
  act(() => result.current.setLayout(next));
  await waitFor(() => expect(result.current.saveState).toBe("error"));
  const newer = { ...next, positions: { a: { x: 70, y: 60 } } };
  act(() => result.current.setLayout(newer));
  await waitFor(async () => {
    expect((await getPendingCanvasWrite(key))?.layout).toEqual(newer);
  });

  vi.mocked(writeCanvasLayout).mockResolvedValueOnce({ layout: newer, revision: 1 });
  act(() => result.current.retrySave());
  await waitFor(() => expect(result.current.saveState).toBe("saved"));
  expect(writeCanvasLayout).toHaveBeenLastCalledWith(
    workspaceId,
    "c",
    "conversation",
    0,
    newer,
  );
  await waitFor(async () => expect(await getPendingCanvasWrite(key)).toBeNull());
  expect(result.current.layout).toEqual(newer);

  const flushWrite = vi.fn();
  expect(await flushPendingCanvasWrites({ write: flushWrite })).toEqual([]);
  expect(flushWrite).not.toHaveBeenCalled();
});

it("persists collapse and focus view state changes through the layout signature", async () => {
  vi.mocked(writeCanvasLayout).mockImplementation(async (_w, _c, _k, revision, layout) => ({
    layout,
    revision: revision + 1,
  }));
  const { result } = renderHook(() => useCanvasLayout(workspaceId, "c", "conversation"));
  await waitFor(() => expect(result.current.ready).toBe(true));
  const withViewState: CanvasLayout = {
    ...next,
    collapsedNodeIds: ["a"],
    focusMode: true,
    focusNodeId: "a",
  };
  act(() => result.current.setLayout(withViewState));
  await waitFor(() =>
    expect(writeCanvasLayout).toHaveBeenCalledWith(
      workspaceId,
      "c",
      "conversation",
      0,
      withViewState,
    ),
  );
});

it("normalizes legacy server and cached layouts missing view state fields", async () => {
  const legacy = {
    version: "spine-v1",
    topologyKey: "a",
    viewport: null,
    positions: { a: { x: 20, y: 30 } },
  } as unknown as CanvasLayout;
  localStorage.setItem(
    `graphmind:canvas-draft:${JSON.stringify([workspaceId, "c", "conversation"])}`,
    JSON.stringify({ layout: legacy, revision: 1 }),
  );
  vi.mocked(readCanvasLayout).mockResolvedValue({ layout: legacy, revision: 1 });
  const { result } = renderHook(() => useCanvasLayout(workspaceId, "c", "conversation"));
  await waitFor(() => expect(result.current.ready).toBe(true));
  expect(result.current.layout).toEqual({
    ...legacy,
    collapsedNodeIds: [],
    focusMode: false,
    focusNodeId: null,
  });
  expect(result.current.conflict).toBe(false);
});

it("rejects malformed cached view state instead of trusting it", async () => {
  const malformed = {
    ...next,
    collapsedNodeIds: "not-a-list",
  } as unknown as CanvasLayout;
  localStorage.setItem(
    `graphmind:canvas-draft:${JSON.stringify([workspaceId, "c", "conversation"])}`,
    JSON.stringify({ layout: malformed, revision: 1 }),
  );
  const remote = { ...next, focusMode: true, focusNodeId: "a" };
  vi.mocked(readCanvasLayout).mockResolvedValue({ layout: remote, revision: 2 });
  const { result } = renderHook(() => useCanvasLayout(workspaceId, "c", "conversation"));
  await waitFor(() => expect(result.current.ready).toBe(true));
  expect(result.current.conflict).toBe(false);
  expect(result.current.layout).toEqual(remote);
  expect(writeCanvasLayout).not.toHaveBeenCalled();
});
