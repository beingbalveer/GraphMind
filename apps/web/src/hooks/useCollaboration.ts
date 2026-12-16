"use client";

import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import type { CanvasKind } from "@/lib/canvasApi";
import type { CanvasLayout } from "@/lib/canvas/types";
import {
  attachCanvasCollabTransport,
  applyRemoteCanvasLayout,
  type CanvasCollabTransport,
} from "@/lib/canvas/layoutPersistence";
import {
  applyCollabOp,
  createLocalDeleteOp,
  createLocalOp,
  emptyCollabState,
  materializeCollab,
  normalizeCollabState,
  normalizeCollabOp,
  type CollaborationOp,
  type CollaborationState,
} from "@/lib/collaboration/crdt";
import {
  collaborationWebSocketUrl,
  isCollaborationEnabled,
  type CollaborationCursor,
  type CollaborationKind,
  type CollaborationPeer,
} from "@/lib/collaboration/collabApi";

export interface CollaborationPresenceUpdate {
  cursor?: CollaborationCursor | null;
  typing?: boolean;
  focusNodeId?: string | null;
}

export interface UseCollaborationOptions {
  workspaceId?: string;
  chatId?: string;
  kind?: CollaborationKind;
  layout?: CanvasLayout | null;
  enabled?: boolean;
  /** Attach the layout save queue to collaboration (disabled for presence-only chat mounts). */
  syncLayout?: boolean;
}

export interface CollaborationController {
  enabled: boolean;
  connected: boolean;
  canWrite: boolean;
  actorId: string;
  peers: CollaborationPeer[];
  sendPresence: (update: CollaborationPresenceUpdate) => void;
  setCursor: (cursor: CollaborationCursor | null) => void;
  setTyping: (typing: boolean) => void;
  setFocusNode: (nodeId: string | null) => void;
}

const EMPTY_LAYOUT: CanvasLayout = {
  version: "spine-v1",
  positions: {},
  viewport: null,
  topologyKey: "",
  collapsedNodeIds: [],
  focusMode: false,
  focusNodeId: null,
};

function layoutFromState(state: CollaborationState): CanvasLayout | null {
  const hasRecognizedField = Object.keys(state.fields).some(
    (field) => field.startsWith("positions.") || field === "viewport" || field === "topologyKey",
  );
  if (!hasRecognizedField) return null;
  const visible = materializeCollab(state);
  const positions: CanvasLayout["positions"] = {};
  for (const [field, value] of Object.entries(visible)) {
    if (!field.startsWith("positions.")) continue;
    const id = field.slice("positions.".length);
    if (!id || !value || typeof value !== "object") continue;
    const point = value as Record<string, unknown>;
    if (typeof point.x !== "number" || typeof point.y !== "number") continue;
    if (!Number.isFinite(point.x) || !Number.isFinite(point.y)) continue;
    positions[id] = { x: point.x, y: point.y };
  }
  let viewport: CanvasLayout["viewport"] = null;
  const rawViewport = visible.viewport;
  if (rawViewport && typeof rawViewport === "object") {
    const candidate = rawViewport as Record<string, unknown>;
    if (
      typeof candidate.x === "number" &&
      typeof candidate.y === "number" &&
      typeof candidate.zoom === "number" &&
      Number.isFinite(candidate.x) &&
      Number.isFinite(candidate.y) &&
      Number.isFinite(candidate.zoom) &&
      candidate.zoom >= 0.05 &&
      candidate.zoom <= 4
    ) {
      viewport = { x: candidate.x, y: candidate.y, zoom: candidate.zoom };
    }
  }
  const topologyKey = typeof visible.topologyKey === "string" ? visible.topologyKey : "";
  return {
    version: "spine-v1",
    positions,
    viewport,
    topologyKey,
    collapsedNodeIds: [],
    focusMode: false,
    focusNodeId: null,
  };
}

function buildOpsFromLayouts(
  previousLayout: CanvasLayout | null,
  nextLayout: CanvasLayout,
  actorId: string,
  clockRef: { current: number },
  stateRef: { current: CollaborationState },
): CollaborationOp[] {
  const previous = previousLayout ?? EMPTY_LAYOUT;
  const ops: CollaborationOp[] = [];
  const pushSet = (field: string, value: unknown) => {
    clockRef.current = Math.max(clockRef.current, stateRef.current.clock) + 1;
    const op = createLocalOp(actorId, clockRef.current, field, value);
    stateRef.current = applyCollabOp(stateRef.current, op).state;
    ops.push(op);
  };
  const pushDelete = (field: string) => {
    clockRef.current = Math.max(clockRef.current, stateRef.current.clock) + 1;
    const op = createLocalDeleteOp(actorId, clockRef.current, field);
    stateRef.current = applyCollabOp(stateRef.current, op).state;
    ops.push(op);
  };
  const positionIds = new Set([
    ...Object.keys(previous.positions),
    ...Object.keys(nextLayout.positions),
  ]);
  for (const itemId of positionIds) {
    const prev = previous.positions[itemId];
    const next = nextLayout.positions[itemId];
    if (!next) {
      if (prev) pushDelete(`positions.${itemId}`);
      continue;
    }
    if (!prev || prev.x !== next.x || prev.y !== next.y) {
      pushSet(`positions.${itemId}`, { x: next.x, y: next.y });
    }
  }
  if (JSON.stringify(previous.viewport) !== JSON.stringify(nextLayout.viewport)) {
    if (nextLayout.viewport) pushSet("viewport", nextLayout.viewport);
    else if (previous.viewport) pushDelete("viewport");
  }
  if (previous.topologyKey !== nextLayout.topologyKey) {
    if (nextLayout.topologyKey) pushSet("topologyKey", nextLayout.topologyKey);
    else pushDelete("topologyKey");
  }
  return ops;
}

function normalizePeer(raw: unknown): CollaborationPeer | null {
  if (!raw || typeof raw !== "object") return null;
  const source = raw as Record<string, unknown>;
  const connectionId = String(source.connectionId ?? "");
  const userId = String(source.userId ?? "");
  if (!connectionId || !userId) return null;
  const cursorRaw = source.cursor;
  let cursor: CollaborationCursor | null = null;
  if (cursorRaw && typeof cursorRaw === "object") {
    const c = cursorRaw as Record<string, unknown>;
    if (typeof c.x === "number" && typeof c.y === "number" && Number.isFinite(c.x) && Number.isFinite(c.y)) {
      cursor = { x: c.x, y: c.y };
    }
  }
  return {
    connectionId,
    userId,
    displayName: String(source.displayName || "Collaborator"),
    role: String(source.role || "viewer"),
    cursor,
    typing: Boolean(source.typing),
    focusNodeId: typeof source.focusNodeId === "string" ? source.focusNodeId : null,
  };
}

export function useCollaboration({
  workspaceId,
  chatId,
  kind = "conversation",
  layout = null,
  enabled: enabledOverride,
  syncLayout = true,
}: UseCollaborationOptions = {}): CollaborationController {
  const enabled = enabledOverride ?? isCollaborationEnabled();
  const [connected, setConnected] = useState(false);
  const [peers, setPeers] = useState<CollaborationPeer[]>([]);
  const [canWrite, setCanWrite] = useState(false);
  const [actorId, setActorId] = useState("");

  const wsRef = useRef<WebSocket | null>(null);
  const connectedRef = useRef(false);
  const canWriteRef = useRef(false);
  const selfConnectionIdRef = useRef<string | null>(null);
  const stateRef = useRef<CollaborationState>(emptyCollabState());
  const clockRef = useRef(0);
  // Server-normalized identity from the authenticated snapshot. Using the same
  // actor id locally and on the server is required for deterministic tie-breaks.
  const actorIdRef = useRef("");
  const peersRef = useRef<Map<string, CollaborationPeer>>(new Map());
  const layoutRef = useRef<CanvasLayout | null>(layout);
  layoutRef.current = layout;
  const lastLayoutRef = useRef<CanvasLayout | null>(null);
  const generationRef = useRef(0);
  const pendingCursorRef = useRef<CollaborationCursor | null | undefined>(undefined);
  const cursorTimerRef = useRef<ReturnType<typeof setTimeout> | null>(null);
  const lastCursorSentRef = useRef(0);

  const publishPeers = useCallback(() => {
    setPeers(Array.from(peersRef.current.values()));
  }, []);

  const transport = useMemo<CanvasCollabTransport>(
    () => ({
      isConnected: () =>
        connectedRef.current &&
        canWriteRef.current &&
        wsRef.current?.readyState === 1,
      publishLayout: (nextLayout) => {
        if (!connectedRef.current || !canWriteRef.current || !actorIdRef.current) return;
        const socket = wsRef.current;
        if (!socket || socket.readyState !== 1) return;
        const ops = buildOpsFromLayouts(
          lastLayoutRef.current,
          nextLayout,
          actorIdRef.current,
          clockRef,
          stateRef,
        );
        lastLayoutRef.current = nextLayout;
        if (!ops.length) return;
        try {
          socket.send(JSON.stringify({ type: "ops", ops }));
        } catch {
          // Force the close/fallback path so a failed send still saves via REST.
          try {
            socket.close();
          } catch {
            // The close handler falls back to the REST layout queue.
          }
        }
      },
    }),
    [],
  );

  const sendPresence = useCallback((update: CollaborationPresenceUpdate) => {
    if (!connectedRef.current) return;
    const socket = wsRef.current;
    if (!socket || socket.readyState !== 1) return;
    try {
      socket.send(JSON.stringify({ type: "presence", ...update }));
    } catch {
      // Presence is ephemeral; a failed send is safe to drop.
    }
  }, []);

  const setCursor = useCallback(
    (cursor: CollaborationCursor | null) => {
      const now = Date.now();
      const send = () => {
        lastCursorSentRef.current = Date.now();
        sendPresence({ cursor });
      };
      if (now - lastCursorSentRef.current >= 50) {
        send();
        return;
      }
      pendingCursorRef.current = cursor;
      if (cursorTimerRef.current) return;
      cursorTimerRef.current = setTimeout(() => {
        cursorTimerRef.current = null;
        const pending = pendingCursorRef.current;
        pendingCursorRef.current = undefined;
        if (pending !== undefined) {
          lastCursorSentRef.current = Date.now();
          sendPresence({ cursor: pending });
        }
      }, 50);
    },
    [sendPresence],
  );

  const setTyping = useCallback(
    (typing: boolean) => sendPresence({ typing }),
    [sendPresence],
  );
  const setFocusNode = useCallback(
    (nodeId: string | null) => sendPresence({ focusNodeId: nodeId }),
    [sendPresence],
  );

  useEffect(() => {
    if (!enabled || !workspaceId || !chatId || typeof WebSocket === "undefined") {
      return;
    }
    let disposed = false;
    let transportAttached = false;
    lastLayoutRef.current = null;
    let currentSocket: WebSocket | null = null;
    let reconnectTimer: ReturnType<typeof setTimeout> | null = null;
    let heartbeatTimer: ReturnType<typeof setInterval> | null = null;
    let attempt = 0;

    const roomKind = kind as CollaborationKind;
    const wsKind: CanvasKind = kind === "curriculum" ? "curriculum" : "conversation";

    const detachTransport = () => {
      if (transportAttached) {
        attachCanvasCollabTransport(workspaceId, chatId, wsKind, null);
        transportAttached = false;
      }
    };

    const publishLocalLayoutIfNeeded = (socket: WebSocket, seedFromCurrent: boolean) => {
      if (!canWriteRef.current || !actorIdRef.current) return;
      const currentLayout = layoutRef.current;
      if (!seedFromCurrent || !currentLayout) return;
      const ops = buildOpsFromLayouts(
        lastLayoutRef.current,
        currentLayout,
        actorIdRef.current,
        clockRef,
        stateRef,
      );
      lastLayoutRef.current = currentLayout;
      if (ops.length && socket.readyState === 1) {
        socket.send(JSON.stringify({ type: "ops", ops }));
      }
    };

    const applyRemoteOps = (incoming: CollaborationOp[]) => {
      let nextState = stateRef.current;
      for (const op of incoming) {
        const result = applyCollabOp(nextState, op);
        nextState = result.state;
        clockRef.current = Math.max(clockRef.current, op.clock);
      }
      stateRef.current = nextState;
      const derived = layoutFromState(nextState);
      if (derived) {
        lastLayoutRef.current = derived;
        if (syncLayout) applyRemoteCanvasLayout(workspaceId, chatId, wsKind, derived);
      }
    };

    const handleMessage = (message: Record<string, unknown>, socket: WebSocket) => {
      const type = message.type;
      if (type === "snapshot") {
        const state = normalizeCollabState(message.state);
        stateRef.current = state;
        let maxClock = state.clock;
        if (Array.isArray(message.ops)) {
          for (const rawOp of message.ops) {
            try {
              maxClock = Math.max(maxClock, normalizeCollabOp(rawOp).clock);
            } catch {
              // Ignore malformed replay metadata; snapshot state stays authoritative.
            }
          }
        }
        clockRef.current = maxClock;
        const self = normalizePeer(message.self);
        selfConnectionIdRef.current = self?.connectionId ?? null;
        if (self?.userId) {
          actorIdRef.current = self.userId;
          setActorId(self.userId);
        }
        const role = String(message.role ?? self?.role ?? "viewer");
        const writable = role === "owner" || role === "editor";
        canWriteRef.current = writable;
        setCanWrite(writable);
        peersRef.current = new Map();
        if (Array.isArray(message.peers)) {
          for (const rawPeer of message.peers) {
            const peer = normalizePeer(rawPeer);
            if (peer && peer.connectionId !== selfConnectionIdRef.current) {
              peersRef.current.set(peer.connectionId, peer);
            }
          }
        }
        publishPeers();
        const derived = layoutFromState(state);
        if (derived) {
          lastLayoutRef.current = derived;
          if (syncLayout) applyRemoteCanvasLayout(workspaceId, chatId, wsKind, derived);
        } else {
          lastLayoutRef.current = null;
          if (syncLayout) publishLocalLayoutIfNeeded(socket, true);
        }
        connectedRef.current = true;
        setConnected(true);
        attempt = 0;
        if (syncLayout && writable && !transportAttached) {
          attachCanvasCollabTransport(workspaceId, chatId, wsKind, transport);
          transportAttached = true;
        }
        return;
      }
      if (type === "op") {
        try {
          applyRemoteOps([normalizeCollabOp(message.op)]);
        } catch {
          // Ignore invalid remote op frames.
        }
        return;
      }
      if (type === "presence") {
        const peer = normalizePeer(message.peer);
        if (!peer) return;
        if (message.event === "leave") peersRef.current.delete(peer.connectionId);
        else peersRef.current.set(peer.connectionId, peer);
        publishPeers();
        return;
      }
      if (type === "error") {
        const code = String(message.code ?? "");
        if (
          code === "rate_limited" ||
          code === "persistence_failed" ||
          code === "invalid_op" ||
          code === "op_too_large" ||
          code === "too_many_ops" ||
          code === "forbidden" ||
          code === "document_unavailable" ||
          code === "op_conflict"
        ) {
          // A rejected op was optimistically marked clean by the layout queue.
          // Detaching the transport immediately falls back to the REST PUT path
          // so the local edit is persisted instead of silently dropped.
          detachTransport();
        }
      }
    };

    const scheduleReconnect = () => {
      if (disposed || reconnectTimer) return;
      const delay = Math.min(8000, 500 * 2 ** Math.min(attempt, 4));
      attempt += 1;
      reconnectTimer = setTimeout(() => {
        reconnectTimer = null;
        connect();
      }, delay);
    };

    const handleDisconnect = () => {
      const wasConnected = connectedRef.current;
      connectedRef.current = false;
      canWriteRef.current = false;
      setConnected(false);
      setCanWrite(false);
      if (peersRef.current.size) {
        peersRef.current.clear();
        publishPeers();
      }
      if (wasConnected || transportAttached) detachTransport();
    };

    const connect = () => {
      if (disposed) return;
      let socket: WebSocket;
      try {
        socket = new WebSocket(collaborationWebSocketUrl(workspaceId, chatId, roomKind));
      } catch {
        scheduleReconnect();
        return;
      }
      currentSocket = socket;
      wsRef.current = socket;
      const generation = ++generationRef.current;
      socket.onopen = () => {
        // Snapshot message follows immediately; presence heartbeat starts below.
      };
      socket.onmessage = (event: MessageEvent) => {
        if (disposed || generation !== generationRef.current) return;
        let parsed: unknown;
        try {
          parsed = typeof event.data === "string" ? JSON.parse(event.data) : null;
        } catch {
          return;
        }
        if (parsed && typeof parsed === "object") {
          handleMessage(parsed as Record<string, unknown>, socket);
        }
      };
      socket.onerror = () => {
        try {
          socket.close();
        } catch {
          // onclose handles fallback + reconnect.
        }
      };
      socket.onclose = () => {
        if (disposed || generation !== generationRef.current) return;
        if (wsRef.current === socket) wsRef.current = null;
        handleDisconnect();
        scheduleReconnect();
      };
    };

    connect();
    heartbeatTimer = setInterval(() => {
      const socket = wsRef.current;
      if (socket && socket.readyState === 1) {
        try {
          socket.send(JSON.stringify({ type: "ping" }));
        } catch {
          // Ignore transient heartbeat errors.
        }
      }
    }, 10000);

    return () => {
      disposed = true;
      generationRef.current += 1;
      if (reconnectTimer) clearTimeout(reconnectTimer);
      if (heartbeatTimer) clearInterval(heartbeatTimer);
      const socket = currentSocket;
      if (socket) {
        socket.onopen = null;
        socket.onmessage = null;
        socket.onclose = null;
        socket.onerror = null;
        try {
          socket.close();
        } catch {
          // Ignore close errors during unmount.
        }
      }
      if (wsRef.current === socket) wsRef.current = null;
      connectedRef.current = false;
      canWriteRef.current = false;
      detachTransport();
      setConnected(false);
      setCanWrite(false);
      peersRef.current.clear();
      setPeers([]);
    };
  }, [enabled, workspaceId, chatId, kind, syncLayout, transport, publishPeers]);

  useEffect(
    () => () => {
      if (cursorTimerRef.current) clearTimeout(cursorTimerRef.current);
      cursorTimerRef.current = null;
    },
    [],
  );

  return {
    enabled,
    connected,
    canWrite,
    actorId,
    peers,
    sendPresence,
    setCursor,
    setTyping,
    setFocusNode,
  };
}
