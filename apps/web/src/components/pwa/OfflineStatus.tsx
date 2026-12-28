"use client";

import { AlertTriangle, RefreshCw, Wifi, WifiOff } from "lucide-react";
import { Badge, type BadgeProps } from "@/components/ui/badge";
import { useOfflineStatus } from "@/hooks/useOfflineStatus";

export function OfflineStatus() {
  const { online, fromCache, pendingWrites, conflict, storageAvailable } =
    useOfflineStatus();

  let variant: BadgeProps["variant"] = "success";
  let label = "Online";
  let title = "Connected to the network.";
  let icon = <Wifi aria-hidden="true" className="size-3" />;

  if (!online) {
    variant = "warning";
    icon = <WifiOff aria-hidden="true" className="size-3" />;
    if (storageAvailable) {
      label = pendingWrites > 0 ? `Offline · ${pendingWrites} queued` : "Offline";
      title =
        pendingWrites > 0
          ? "You are offline. Cached workspaces open read-only; queued canvas changes sync automatically."
          : "You are offline. Cached workspaces open read-only; canvas layout changes are queued.";
    } else {
      label = pendingWrites > 0 ? `Offline · limited · ${pendingWrites} queued` : "Offline · limited";
      title =
        "You are offline and offline storage is unavailable in this browser. Cached views and queued edits are disabled.";
    }
  } else if (conflict) {
    variant = "destructive";
    label = "Sync conflict";
    icon = <AlertTriangle aria-hidden="true" className="size-3" />;
    title =
      "A canvas changed elsewhere. Reload the latest canvas before saving again.";
  } else if (pendingWrites > 0) {
    variant = "info";
    label = `Syncing ${pendingWrites}`;
    icon = (
      <RefreshCw
        aria-hidden="true"
        className="size-3 animate-spin motion-reduce:animate-none"
      />
    );
    title = `${pendingWrites} queued canvas update${pendingWrites === 1 ? "" : "s"} will sync automatically.`;
  } else if (fromCache) {
    variant = "info";
    label = "Cached view";
    icon = <Wifi aria-hidden="true" className="size-3" />;
    title = "Showing cached workspace data. Reconnect to refresh.";
  }

  return (
    <Badge
      variant={variant}
      role="status"
      aria-live="polite"
      data-testid="offline-status"
      data-online={String(online)}
      data-pending={String(pendingWrites)}
      data-conflict={String(conflict)}
      data-cached={String(fromCache)}
      data-storage-available={String(storageAvailable)}
      title={title}
      className="gap-1.5 whitespace-nowrap"
    >
      {icon}
      <span>{label}</span>
    </Badge>
  );
}
