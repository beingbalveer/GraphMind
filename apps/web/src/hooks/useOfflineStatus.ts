"use client";

import { useEffect, useSyncExternalStore } from "react";
import {
  getOfflineStatus,
  getServerOfflineStatus,
  setOnlineStatus,
  subscribeOfflineStatus,
} from "@/lib/offline/status";
import {
  flushPendingCanvasWrites,
  refreshPendingCanvasWriteStatus,
} from "@/lib/offline/syncQueue";

/**
 * Reactive online/offline/cache/queue status. Listens to browser network
 * events, refreshes pending queue state, and drains queued canvas writes on
 * startup and reconnect.
 */
export function useOfflineStatus() {
  const status = useSyncExternalStore(
    subscribeOfflineStatus,
    getOfflineStatus,
    getServerOfflineStatus,
  );

  useEffect(() => {
    const readOnline = () =>
      typeof navigator === "undefined" || typeof navigator.onLine !== "boolean"
        ? true
        : navigator.onLine;

    const markOnline = () => setOnlineStatus(readOnline());
    markOnline();
    void refreshPendingCanvasWriteStatus().catch(() => undefined);
    if (readOnline()) {
      void flushPendingCanvasWrites().catch(() => undefined);
    }

    const handleOnline = () => {
      setOnlineStatus(true);
      void refreshPendingCanvasWriteStatus()
        .then(() => flushPendingCanvasWrites())
        .catch(() => undefined);
    };
    const handleOffline = () => setOnlineStatus(false);
    if (typeof window !== "undefined") {
      window.addEventListener("online", handleOnline);
      window.addEventListener("offline", handleOffline);
    }
    return () => {
      if (typeof window !== "undefined") {
        window.removeEventListener("online", handleOnline);
        window.removeEventListener("offline", handleOffline);
      }
    };
  }, []);

  return status;
}
