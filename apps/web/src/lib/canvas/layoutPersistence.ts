import { ApiError } from "@/lib/apiClient";
import { readCanvasLayout, writeCanvasLayout, type CanvasKind } from "@/lib/canvasApi";
import type { CanvasLayout } from "./types";
import {
  canvasLayoutSignature,
  confirmCanvasWriteAcknowledged,
  createCanvasOperationId,
  discardPendingCanvasWrite,
  enqueueCanvasWrite,
  markCanvasWriteConflict,
  subscribeCanvasWriteSynced,
  type PendingCanvasWrite,
} from "@/lib/offline/syncQueue";
import { setCanvasConflict } from "@/lib/offline/status";

export const MAX_CACHED_CANVAS_POSITIONS = 20000;

interface Draft {
  layout: CanvasLayout | null; revision: number; ready: boolean;
  dirty: boolean; saving: boolean; conflict: boolean; loadError: string | null;
  saveState: "saved" | "saving" | "error";
}
const empty: Draft = { layout: null, revision: 0, ready: false, dirty: false,
  saving: false, conflict: false, loadError: null, saveState: "saved" };
export interface CanvasCollabTransport {
  isConnected: () => boolean;
  publishLayout: (layout: CanvasLayout) => void;
}
const queues = new Map<string, CanvasSaveQueue>();
const signature = canvasLayoutSignature;

/** Normalize legacy cached/server layouts whose view-state fields are absent. */
export function normalizeCanvasLayout(layout: CanvasLayout): CanvasLayout {
  const collapsed = Array.isArray(layout.collapsedNodeIds)
    ? layout.collapsedNodeIds.filter(
        (id): id is string => typeof id === "string" && id.length > 0 && id.length <= 64,
      )
    : [];
  const focusNodeId =
    typeof layout.focusNodeId === "string" &&
    layout.focusNodeId.trim().length > 0 &&
    layout.focusNodeId.length <= 64
      ? layout.focusNodeId.trim()
      : null;
  return {
    ...layout,
    collapsedNodeIds: Array.from(new Set(collapsed)),
    focusMode: layout.focusMode === true,
    focusNodeId,
  };
}

function cachedDraft(key: string): { layout: CanvasLayout; revision: number } | null {
  try {
    const value = JSON.parse(localStorage.getItem(key) ?? "null");
    if (!value || !Number.isSafeInteger(value.revision) || value.revision < 0) return null;
    const layout = value.layout as CanvasLayout;
    if (layout?.version !== "spine-v1" || typeof layout.topologyKey !== "string" ||
        !layout.positions || Object.keys(layout.positions).length > MAX_CACHED_CANVAS_POSITIONS ||
        Object.values(layout.positions).some(p => !p || !Number.isFinite(p.x) || !Number.isFinite(p.y)) ||
        (layout.viewport !== null && (!layout.viewport || !Number.isFinite(layout.viewport.x) ||
          !Number.isFinite(layout.viewport.y) || !Number.isFinite(layout.viewport.zoom) ||
          layout.viewport.zoom < 0.05 || layout.viewport.zoom > 4))) return null;
    if (layout.collapsedNodeIds !== undefined &&
        (!Array.isArray(layout.collapsedNodeIds) ||
          layout.collapsedNodeIds.length > 500 ||
          layout.collapsedNodeIds.some(id => typeof id !== "string" || id.length === 0 || id.length > 64))) return null;
    if (layout.focusMode !== undefined && typeof layout.focusMode !== "boolean") return null;
    if (layout.focusNodeId !== undefined && layout.focusNodeId !== null &&
        (typeof layout.focusNodeId !== "string" || layout.focusNodeId.length > 64)) return null;
    return { layout: normalizeCanvasLayout(layout), revision: value.revision };
  } catch { return null; }
}

/** Coordinates only: never cache conversation text, credentials or research data. */
class CanvasSaveQueue {
  private state: Draft = empty;
  private listeners = new Set<() => void>();
  private timer: ReturnType<typeof setTimeout> | null = null;
  private pending: Promise<void> | null = null;
  private loaded = false;
  private readGeneration = 0;
  private transport: CanvasCollabTransport | null = null;
  private transportActive = false;
  private pendingRemote: CanvasLayout | null = null;
  private operationId: string | null = null;
  private queueChain: Promise<void> = Promise.resolve();
  private unsubscribeSynced: (() => void) | null = null;
  private readonly cacheKey: string;
  constructor(private readonly key: string, private readonly workspaceId: string | undefined,
    private readonly chatId: string | undefined, private readonly kind: CanvasKind) {
    this.cacheKey = `graphmind:canvas-draft:${key}`;
    this.unsubscribeSynced = subscribeCanvasWriteSynced((record, stored) => {
      if (record.key !== this.key) return;
      this.applySyncedWrite(record, stored.revision);
    });
  }
  private applySyncedWrite(record: PendingCanvasWrite, revision: number) {
    const current = this.state;
    if (!current.ready) return;
    const sameLayout = signature(current.layout) === signature(record.layout);
    if (sameLayout) {
      this.operationId = null;
      setCanvasConflict(false);
      this.publish({ ...current, revision, saving: false, dirty: false,
        conflict: false, saveState: "saved" });
      return;
    }
    if (current.layout) {
      this.publish({ ...current, revision, saving: false, dirty: true,
        conflict: false, saveState: "saving" });
      this.schedule();
    }
  }
  snapshot = () => this.state;
  serverSnapshot = () => empty;
  subscribe = (listener: () => void) => {
    this.listeners.add(listener);
    if (!this.loaded) { this.loaded = true; void this.load(false); }
    return () => {
      this.listeners.delete(listener);
      if (!this.listeners.size) {
        this.cancelTimer();
        // Existing in-flight work continues with the newest draft afterward.
        if (this.state.saveState !== "error") void this.save();
        this.release();
      }
    };
  };
  private release() {
    if (!this.listeners.size && !this.pending && this.state.ready && queues.get(this.key) === this) {
      queues.delete(this.key);
      this.unsubscribeSynced?.();
      this.unsubscribeSynced = null;
    }
  }
  private cancelTimer() {
    if (this.timer !== null) clearTimeout(this.timer);
    this.timer = null;
  }
  /** Serialize pending-record updates so the newest failed/offline layout wins. */
  private queueWrite(layout: CanvasLayout, baseRevision: number, operationId: string): Promise<void> {
    if (!this.workspaceId || !this.chatId) return Promise.resolve();
    const workspaceId = this.workspaceId;
    const chatId = this.chatId;
    const kind = this.kind;
    this.queueChain = this.queueChain
      .then(async () => {
        await enqueueCanvasWrite({ workspaceId, chatId, kind, layout, baseRevision, operationId });
      })
      .catch(() => undefined);
    return this.queueChain;
  }
  private publish(state: Draft) {
    this.state = state;
    if (this.workspaceId && this.chatId) {
      try {
        if (state.dirty && state.layout) localStorage.setItem(this.cacheKey,
          JSON.stringify({ layout: state.layout, revision: state.revision }));
        else if (state.ready) localStorage.removeItem(this.cacheKey);
      } catch { /* A blocked/full browser store does not prevent the server save. */ }
    }
    this.listeners.forEach(listener => listener());
  }
  private async load(discard: boolean) {
    this.cancelTimer();
    if (this.pending) await this.pending;
    const id = ++this.readGeneration;
    if (discard) {
      try { localStorage.removeItem(this.cacheKey); } catch {}
      setCanvasConflict(false);
      this.operationId = null;
      await this.queueChain;
      if (this.workspaceId && this.chatId)
        void discardPendingCanvasWrite(this.key).catch(() => undefined);
    }
    this.publish(empty);
    if (!this.workspaceId || !this.chatId) { this.publish({ ...empty, ready: true }); return; }
    try {
      const stored = await readCanvasLayout(this.workspaceId, this.chatId, this.kind);
      if (id !== this.readGeneration) return;
      if (this.pendingRemote) {
        const remote = this.pendingRemote;
        this.pendingRemote = null;
        this.publish({ ...empty, ready: true, revision: stored.revision, layout: remote });
        this.release();
        return;
      }
      const cached = discard ? null : cachedDraft(this.cacheKey);
      const storedLayout = stored.layout?.version === "spine-v1" ? normalizeCanvasLayout(stored.layout) : stored.layout;
      const different = cached && signature(cached.layout) !== signature(storedLayout);
      const conflict = Boolean(different && cached.revision !== stored.revision);
      setCanvasConflict(conflict);
      this.publish({ ...empty, ready: true, revision: different ? cached.revision : stored.revision,
        layout: different ? cached.layout : storedLayout?.version === "spine-v1" ? storedLayout : null,
        dirty: Boolean(different), conflict, saveState: conflict ? "error" : different ? "saving" : "saved" });
      this.schedule();
      this.release();
    } catch {
      if (id === this.readGeneration) this.publish({ ...empty, loadError: "Could not load your saved canvas." });
    }
  }
  reload = () => this.load(true);
  setLayout = (layout: CanvasLayout | ((previous: CanvasLayout | null) => CanvasLayout)) => {
    if (!this.state.ready) return;
    const next = typeof layout === "function" ? layout(this.state.layout) : layout;
    if (signature(next) === signature(this.state.layout)) return;
    if (this.transport?.isConnected()) {
      this.publish({ ...this.state, layout: next, dirty: false, saveState: "saved", conflict: false });
      this.transport.publishLayout(next);
      return;
    }
    if (!this.operationId) this.operationId = createCanvasOperationId();
    // While a failed save is queued, coalesce every newer edit into the pending
    // record so reconnects never flush an older layout over this one.
    const coalesceQueued = this.state.saveState === "error" && !this.state.conflict;
    this.publish({ ...this.state, layout: next, dirty: true,
      saveState: this.state.conflict || this.state.saveState === "error" ? "error" : "saving" });
    if (coalesceQueued) {
      void this.queueWrite(next, this.state.revision, this.operationId);
    }
    this.schedule();
  };
  attachTransport = (transport: CanvasCollabTransport | null) => {
    const wasActive = this.transportActive || Boolean(this.transport?.isConnected());
    if (this.transport === transport) {
      if (!transport) this.transportActive = false;
      return;
    }
    this.transport = transport;
    if (transport?.isConnected()) {
      this.transportActive = true;
      this.cancelTimer();
    } else {
      this.transportActive = false;
      if (wasActive) this.fallbackToServer();
    }
  };
  applyRemoteLayout = (layout: CanvasLayout) => {
    if (layout.version !== "spine-v1") return;
    if (!this.state.ready) { this.pendingRemote = layout; return; }
    const nextLayout = this.state.layout ? {
      ...layout,
      collapsedNodeIds: this.state.layout.collapsedNodeIds,
      focusMode: this.state.layout.focusMode,
      focusNodeId: this.state.layout.focusNodeId,
    } : layout;
    if (signature(nextLayout) === signature(this.state.layout)) {
      if (this.state.dirty || this.state.conflict) {
        this.publish({ ...this.state, dirty: false, saveState: "saved", conflict: false });
      }
      return;
    }
    this.publish({ ...this.state, layout: nextLayout, dirty: false, saveState: "saved", conflict: false });
  };
  private fallbackToServer() {
    if (!this.workspaceId || !this.chatId || !this.state.ready || !this.state.layout || this.state.conflict) return;
    const workspaceId = this.workspaceId;
    const chatId = this.chatId;
    void (async () => {
      try {
        const stored = await readCanvasLayout(workspaceId, chatId, this.kind);
        if (this.transport?.isConnected()) return;
        if (!this.state.ready || !this.state.layout || this.state.conflict) return;
        this.publish({ ...this.state, revision: Math.max(this.state.revision, stored.revision),
          dirty: true, saveState: "saving", conflict: false });
        await this.save();
      } catch { /* Keep the current canvas usable; the next edit retries the REST path. */ }
    })();
  }
  private schedule() {
    this.cancelTimer();
    if (this.transport?.isConnected()) return;
    if (!this.state.dirty || this.pending || this.state.conflict || this.state.saveState === "error") return;
    if (!this.listeners.size) { void this.save(); return; }
    this.timer = setTimeout(() => { void this.save(); }, 500);
  }
  retrySave = () => {
    if (this.pending) {
      void this.pending.then(() => { void this.save(); });
      return;
    }
    void this.save();
  };
  private save(): Promise<void> {
    if (this.pending) return this.pending;
    const current = this.state;
    if (!current.ready || !current.dirty || current.conflict || !current.layout) return Promise.resolve();
    this.cancelTimer();
    if (!this.workspaceId || !this.chatId) {
      this.publish({ ...current, dirty: false, saveState: "saved" }); return Promise.resolve();
    }
    const sent = current.layout;
    const sentRevision = current.revision;
    const operationId = this.operationId ?? (this.operationId = createCanvasOperationId());
    this.publish({ ...current, saving: true, saveState: "saving" });
    this.pending = (async () => {
      // Let any coalesced pending-record writes finish before the direct save
      // starts so the acknowledgement can safely clear/drop the queued record.
      await this.queueChain;
      const sentAt = Date.now();
      try {
        const stored = await writeCanvasLayout(this.workspaceId!, this.chatId!, this.kind, sentRevision, sent);
        await confirmCanvasWriteAcknowledged(this.key, sent, stored.revision, sentAt).catch(() => undefined);
        setCanvasConflict(false);
        const changed = signature(this.state.layout) !== signature(sent);
        if (!changed) this.operationId = null;
        this.publish({ ...this.state, revision: stored.revision, saving: false, dirty: Boolean(changed),
          saveState: changed ? "saving" : "saved" });
      } catch (error) {
        const conflict = error instanceof ApiError && error.status === 409;
        if (conflict) {
          const remote = await readCanvasLayout(
            this.workspaceId!,
            this.chatId!,
            this.kind,
          ).catch(() => null);
          if (remote?.layout && signature(remote.layout) === signature(sent)) {
            await confirmCanvasWriteAcknowledged(this.key, sent, remote.revision, sentAt).catch(
              () => undefined,
            );
            setCanvasConflict(false);
            const changed = signature(this.state.layout) !== signature(sent);
            if (!changed) this.operationId = null;
            this.publish({
              ...this.state,
              revision: remote.revision,
              saving: false,
              dirty: Boolean(changed),
              conflict: false,
              saveState: changed ? "saving" : "saved",
            });
          } else {
            setCanvasConflict(true);
            void markCanvasWriteConflict(this.key).catch(() => undefined);
            this.publish({ ...this.state, saving: false, conflict, saveState: "error" });
          }
        } else {
          this.publish({ ...this.state, saving: false, conflict, saveState: "error" });
          const latest = this.state.layout ?? sent;
          void this.queueWrite(latest, sentRevision, operationId);
        }
      }
    })().finally(() => {
      this.pending = null;
      this.schedule();
      this.release();
    });
    return this.pending;
  }
}

export function canvasSaveQueue(workspaceId: string | undefined, chatId: string | undefined, kind: CanvasKind) {
  const key = JSON.stringify([workspaceId, chatId, kind]);
  let queue = typeof window !== "undefined" ? queues.get(key) : undefined;
  if (!queue) {
    queue = new CanvasSaveQueue(key, workspaceId, chatId, kind);
    if (typeof window !== "undefined") queues.set(key, queue);
  }
  return queue;
}

export function attachCanvasCollabTransport(
  workspaceId: string | undefined, chatId: string | undefined, kind: CanvasKind,
  transport: CanvasCollabTransport | null,
) {
  if (!workspaceId || !chatId) return;
  canvasSaveQueue(workspaceId, chatId, kind).attachTransport(transport);
}

export function applyRemoteCanvasLayout(
  workspaceId: string | undefined, chatId: string | undefined, kind: CanvasKind, layout: CanvasLayout,
) {
  if (!workspaceId || !chatId) return;
  canvasSaveQueue(workspaceId, chatId, kind).applyRemoteLayout(layout);
}
