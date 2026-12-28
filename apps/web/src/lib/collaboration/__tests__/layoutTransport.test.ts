import { act, renderHook, waitFor } from "@testing-library/react";
import { beforeEach, expect, it, vi } from "vitest";
import { readCanvasLayout, writeCanvasLayout } from "@/lib/canvasApi";
import { attachCanvasCollabTransport } from "@/lib/canvas/layoutPersistence";
import { useCanvasLayout } from "@/hooks/useCanvasLayout";
import type { CanvasLayout } from "@/lib/canvas/types";

vi.mock("@/lib/canvasApi", () => ({ readCanvasLayout: vi.fn(), writeCanvasLayout: vi.fn() }));

const layout: CanvasLayout = {
  version: "spine-v1",
  topologyKey: "t",
  viewport: null,
  positions: { a: { x: 1, y: 2 } },
  collapsedNodeIds: [],
  focusMode: false,
  focusNodeId: null,
};
const moved: CanvasLayout = {
  ...layout,
  positions: { a: { x: 9, y: 9 } },
};

let workspaceId = "w";
let seq = 0;
beforeEach(() => {
  workspaceId = `w-${++seq}`;
  vi.stubGlobal("localStorage", {
    getItem: () => null,
    setItem: () => undefined,
    removeItem: () => undefined,
  });
  vi.mocked(readCanvasLayout).mockReset().mockResolvedValue({ layout, revision: 3 });
  vi.mocked(writeCanvasLayout).mockReset().mockResolvedValue({ layout: moved, revision: 4 });
});

it("routes local moves through a connected collaboration transport and falls back to REST on disconnect", async () => {
  const publishLayout = vi.fn();
  let connected = true;
  const transport = { isConnected: () => connected, publishLayout };
  const { result } = renderHook(() => useCanvasLayout(workspaceId, "c", "conversation"));
  await waitFor(() => expect(result.current.ready).toBe(true));
  act(() => {
    attachCanvasCollabTransport(workspaceId, "c", "conversation", transport);
  });
  act(() => result.current.setLayout(moved));
  expect(publishLayout).toHaveBeenCalledWith(moved);
  expect(writeCanvasLayout).not.toHaveBeenCalled();

  connected = false;
  act(() => {
    attachCanvasCollabTransport(workspaceId, "c", "conversation", null);
  });
  await waitFor(() => expect(writeCanvasLayout).toHaveBeenCalledWith(
    workspaceId, "c", "conversation", 3, moved,
  ));
  await waitFor(() => expect(result.current.saveState).toBe("saved"));
});

it("applies remote collaboration layouts into the canvas store", async () => {
  const { result } = renderHook(() => useCanvasLayout(workspaceId, "c", "conversation"));
  await waitFor(() => expect(result.current.ready).toBe(true));
  act(() => {
    attachCanvasCollabTransport(workspaceId, "c", "conversation", {
      isConnected: () => true,
      publishLayout: vi.fn(),
    });
  });
  // applyRemoteCanvasLayout is imported lazily here to keep hook mount isolated.
  const { applyRemoteCanvasLayout } = await import("@/lib/canvas/layoutPersistence");
  act(() => applyRemoteCanvasLayout(workspaceId, "c", "conversation", moved));
  expect(result.current.layout).toEqual(moved);
  expect(result.current.saveState).toBe("saved");
});
