import { act, renderHook } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { useCollaboration } from "@/hooks/useCollaboration";
import { applyCollabOp, createLocalOp, emptyCollabState } from "@/lib/collaboration/crdt";

const persistence = vi.hoisted(() => ({
  attachCanvasCollabTransport: vi.fn(),
  applyRemoteCanvasLayout: vi.fn(),
}));
vi.mock("@/lib/canvas/layoutPersistence", () => persistence);

class FakeWebSocket {
  static instances: FakeWebSocket[] = [];
  url: string;
  readyState = 1;
  sent: string[] = [];
  onopen: (() => void) | null = null;
  onmessage: ((event: { data: string }) => void) | null = null;
  onclose: (() => void) | null = null;
  onerror: (() => void) | null = null;
  closed = false;
  constructor(url: string) {
    this.url = url;
    FakeWebSocket.instances.push(this);
  }
  send(data: string) {
    this.sent.push(data);
  }
  close() {
    if (this.closed) return;
    this.closed = true;
    this.readyState = 3;
  }
  message(payload: unknown) {
    this.onmessage?.({ data: JSON.stringify(payload) });
  }
  serverClose() {
    this.readyState = 3;
    this.closed = true;
    this.onclose?.();
  }
}

const baseLayout = {
  version: "spine-v1" as const,
  positions: { "segment:r": { x: 10, y: 20 } },
  viewport: { x: 1, y: 2, zoom: 0.9 },
  topologyKey: "topo-1",
};

beforeEach(() => {
  FakeWebSocket.instances = [];
  persistence.attachCanvasCollabTransport.mockClear();
  persistence.applyRemoteCanvasLayout.mockClear();
  vi.stubGlobal("WebSocket", FakeWebSocket as unknown as typeof WebSocket);
  vi.useFakeTimers();
});

afterEach(() => {
  vi.useRealTimers();
  vi.unstubAllEnvs();
  vi.unstubAllGlobals();
});

describe("useCollaboration", () => {
  it("stays inert when the feature flag is off", () => {
    vi.stubEnv("NEXT_PUBLIC_COLLABORATION_ENABLED", "false");
    const { result } = renderHook(() =>
      useCollaboration({ workspaceId: "w", chatId: "c", layout: baseLayout }),
    );
    expect(result.current.enabled).toBe(false);
    expect(FakeWebSocket.instances).toHaveLength(0);
    expect(persistence.attachCanvasCollabTransport).not.toHaveBeenCalled();
  });

  it("syncs snapshot, publishes local layout ops, tracks presence, and resyncs on reconnect", () => {
    vi.stubEnv("NEXT_PUBLIC_COLLABORATION_ENABLED", "true");
    const { result, unmount } = renderHook(() =>
      useCollaboration({ workspaceId: "w", chatId: "c", layout: baseLayout }),
    );
    expect(FakeWebSocket.instances).toHaveLength(1);
    const socket = FakeWebSocket.instances[0];
    expect(socket.url).toContain("/api/v1/workspaces/w/chats/c/collaboration/ws?kind=conversation");

    const serverState = applyCollabOp(
      emptyCollabState(),
      createLocalOp("server-user", 3, "positions.segment:r", { x: 50, y: 60 }, "server-op"),
    ).state;
    act(() => {
      socket.message({
        type: "snapshot",
        state: serverState,
        revision: 1,
        ops: [],
        peers: [{
          connectionId: "cn_other", userId: "usr_other", displayName: "Bob",
          role: "editor", cursor: null, typing: false, focusNodeId: null,
        }],
        self: { connectionId: "cn_self", userId: "usr_self", displayName: "Alice", role: "owner" },
        role: "owner",
      });
    });
    expect(result.current.connected).toBe(true);
    expect(result.current.canWrite).toBe(true);
    expect(result.current.peers.map((peer) => peer.displayName)).toEqual(["Bob"]);
    expect(persistence.applyRemoteCanvasLayout).toHaveBeenCalledWith(
      "w", "c", "conversation",
      expect.objectContaining({ positions: { "segment:r": { x: 50, y: 60 } } }),
    );
    const attachedCalls = persistence.attachCanvasCollabTransport.mock.calls;
    const transport = attachedCalls[attachedCalls.length - 1][3];
    expect(typeof transport.publishLayout).toBe("function");

    // Local layout change emits a deterministic CRDT op batch.
    act(() => {
      transport.publishLayout({
        ...baseLayout,
        positions: { "segment:r": { x: 75, y: 85 } },
        viewport: { x: 3, y: 4, zoom: 1.1 },
      });
    });
    const opsFrame = JSON.parse(socket.sent[socket.sent.length - 1]);
    expect(opsFrame.type).toBe("ops");
    expect(opsFrame.ops.map((op: { field: string }) => op.field).sort()).toEqual([
      "positions.segment:r", "topologyKey", "viewport",
    ]);
    expect(opsFrame.ops[0].clock).toBeGreaterThan(3);

    // Presence updates/join/leave update peers and cleanup stale entries.
    act(() => {
      socket.message({
        type: "presence", event: "join",
        peer: { connectionId: "cn_carol", userId: "usr_carol", displayName: "Carol", role: "editor" },
      });
      socket.message({
        type: "presence", event: "update",
        peer: {
          connectionId: "cn_carol", userId: "usr_carol", displayName: "Carol",
          role: "editor", cursor: { x: 5, y: 6 }, typing: true, focusNodeId: "segment:r",
        },
      });
    });
    expect(result.current.peers.find((peer) => peer.displayName === "Carol")?.typing).toBe(true);
    expect(result.current.peers.find((peer) => peer.displayName === "Carol")?.cursor).toEqual({ x: 5, y: 6 });
    act(() => {
      socket.message({
        type: "presence", event: "leave",
        peer: { connectionId: "cn_carol", userId: "usr_carol", displayName: "Carol", role: "editor" },
      });
    });
    expect(result.current.peers.find((peer) => peer.displayName === "Carol")).toBeUndefined();

    // Socket drop falls back to REST transport then reconnects and resyncs.
    act(() => {
      socket.serverClose();
    });
    expect(result.current.connected).toBe(false);
    expect(persistence.attachCanvasCollabTransport).toHaveBeenLastCalledWith(
      "w", "c", "conversation", null,
    );
    act(() => {
      vi.advanceTimersByTime(500);
    });
    expect(FakeWebSocket.instances).toHaveLength(2);
    const second = FakeWebSocket.instances[1];
    persistence.applyRemoteCanvasLayout.mockClear();
    act(() => {
      second.message({
        type: "snapshot",
        state: serverState,
        revision: 2,
        ops: [],
        peers: [],
        self: { connectionId: "cn_self2", userId: "usr_self", displayName: "Alice", role: "owner" },
        role: "owner",
      });
    });
    expect(result.current.connected).toBe(true);
    expect(persistence.applyRemoteCanvasLayout).toHaveBeenCalledWith(
      "w", "c", "conversation",
      expect.objectContaining({ positions: { "segment:r": { x: 50, y: 60 } } }),
    );
    unmount();
  });

  it("degrades safely when the WebSocket constructor fails and retries with bounded backoff", () => {
    vi.stubEnv("NEXT_PUBLIC_COLLABORATION_ENABLED", "true");
    const ThrowingWebSocket = vi.fn(() => {
      throw new Error("offline");
    });
    vi.stubGlobal("WebSocket", ThrowingWebSocket as unknown as typeof WebSocket);
    const { result, unmount } = renderHook(() =>
      useCollaboration({ workspaceId: "w", chatId: "c", layout: baseLayout }),
    );
    expect(result.current.connected).toBe(false);
    expect(persistence.attachCanvasCollabTransport).not.toHaveBeenCalled();
    expect(ThrowingWebSocket).toHaveBeenCalledTimes(1);
    act(() => {
      vi.advanceTimersByTime(500);
    });
    expect(ThrowingWebSocket).toHaveBeenCalledTimes(2);
    act(() => {
      vi.advanceTimersByTime(1000);
    });
    expect(ThrowingWebSocket).toHaveBeenCalledTimes(3);
    unmount();
  });

  it("sends throttled cursor and typing presence while connected", () => {
    vi.stubEnv("NEXT_PUBLIC_COLLABORATION_ENABLED", "true");
    const { result, unmount } = renderHook(() =>
      useCollaboration({ workspaceId: "w", chatId: "c" }),
    );
    const socket = FakeWebSocket.instances[0];
    act(() => {
      socket.message({
        type: "snapshot", state: emptyCollabState(), revision: 0, ops: [], peers: [],
        self: { connectionId: "cn_self", userId: "usr_self", displayName: "Alice", role: "owner" },
        role: "owner",
      });
    });
    act(() => {
      result.current.setTyping(true);
      result.current.setFocusNode("segment:r");
      result.current.setCursor({ x: 1, y: 2 });
    });
    const frames = socket.sent.map((raw) => JSON.parse(raw));
    expect(frames).toEqual(expect.arrayContaining([
      expect.objectContaining({ type: "presence", typing: true }),
      expect.objectContaining({ type: "presence", focusNodeId: "segment:r" }),
      expect.objectContaining({ type: "presence", cursor: { x: 1, y: 2 } }),
    ]));
    unmount();
  });
});
