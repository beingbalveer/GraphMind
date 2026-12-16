export interface OfflineStatusSnapshot {
  online: boolean;
  fromCache: boolean;
  pendingWrites: number;
  conflict: boolean;
  storageAvailable: boolean;
}

const initialOnline =
  typeof navigator !== "undefined" && typeof navigator.onLine === "boolean"
    ? navigator.onLine
    : true;

let snapshot: OfflineStatusSnapshot = {
  online: initialOnline,
  fromCache: false,
  pendingWrites: 0,
  conflict: false,
  storageAvailable: true,
};

let queueConflict = false;
let canvasConflict = false;
const listeners = new Set<() => void>();

function publish(next: Partial<OfflineStatusSnapshot>) {
  const merged = { ...snapshot, ...next };
  if (
    merged.online === snapshot.online &&
    merged.fromCache === snapshot.fromCache &&
    merged.pendingWrites === snapshot.pendingWrites &&
    merged.conflict === snapshot.conflict &&
    merged.storageAvailable === snapshot.storageAvailable
  ) {
    return;
  }
  snapshot = merged;
  listeners.forEach((listener) => listener());
}

export function getOfflineStatus(): OfflineStatusSnapshot {
  return snapshot;
}

const SERVER_STATUS: OfflineStatusSnapshot = {
  online: true,
  fromCache: false,
  pendingWrites: 0,
  conflict: false,
  storageAvailable: true,
};

export function getServerOfflineStatus(): OfflineStatusSnapshot {
  return SERVER_STATUS;
}

export function subscribeOfflineStatus(listener: () => void): () => void {
  listeners.add(listener);
  return () => listeners.delete(listener);
}

export function setOnlineStatus(online: boolean): void {
  publish({ online, conflict: queueConflict || canvasConflict });
}

export function markServedFromCache(): void {
  publish({ fromCache: true });
}

export function markFreshData(): void {
  publish({ fromCache: false });
}

export function setQueueStatus(pendingWrites: number, conflict: boolean): void {
  queueConflict = conflict;
  publish({
    pendingWrites: Math.max(0, pendingWrites),
    conflict: queueConflict || canvasConflict,
  });
}

export function setCanvasConflict(conflict: boolean): void {
  canvasConflict = conflict;
  publish({ conflict: queueConflict || canvasConflict });
}

export function setStorageAvailable(storageAvailable: boolean): void {
  publish({ storageAvailable });
}

export function resetOfflineStatusForTests(overrides: Partial<OfflineStatusSnapshot> = {}): void {
  queueConflict = false;
  canvasConflict = false;
  snapshot = {
    online: true,
    fromCache: false,
    pendingWrites: 0,
    conflict: false,
    storageAvailable: true,
    ...overrides,
  };
  listeners.forEach((listener) => listener());
}
