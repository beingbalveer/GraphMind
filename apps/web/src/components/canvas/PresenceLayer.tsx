"use client";

import React from "react";
import { MousePointer2 } from "lucide-react";
import { Badge } from "@/components/ui/badge";
import { cn } from "@/lib/utils";
import type { CollaborationPeer } from "@/lib/collaboration/collabApi";

export interface PresenceViewport {
  x: number;
  y: number;
  zoom: number;
}

export interface PresenceLayerProps {
  peers: CollaborationPeer[];
  viewport?: PresenceViewport;
  variant?: "canvas" | "inline";
  className?: string;
}

function initials(name: string): string {
  const parts = name.trim().split(/\s+/).filter(Boolean);
  if (!parts.length) return "?";
  if (parts.length === 1) return parts[0].slice(0, 2).toUpperCase();
  return `${parts[0][0]}${parts[1][0]}`.toUpperCase();
}

export function PresenceLayer({
  peers,
  viewport = { x: 0, y: 0, zoom: 1 },
  variant = "canvas",
  className,
}: PresenceLayerProps) {
  const activePeers = peers.filter((peer) => peer.userId);
  if (!activePeers.length) return null;
  const typingPeers = activePeers.filter((peer) => peer.typing);
  const cursorPeers = activePeers.filter((peer) => peer.cursor);

  if (variant === "inline") {
    if (!typingPeers.length && activePeers.length <= 1) return null;
    return (
      <div
        className={cn("flex flex-wrap items-center gap-1.5", className)}
        aria-live="polite"
      >
        {typingPeers.length > 0 && (
          <span role="status" className="text-xs text-foreground-muted">
            {typingPeers.length === 1
              ? `${typingPeers[0].displayName} is typing…`
              : `${typingPeers.map((peer) => peer.displayName).join(", ")} are typing…`}
          </span>
        )}
        {activePeers.map((peer) => (
          <Badge
            key={peer.connectionId}
            variant="info"
            aria-label={`${peer.displayName} is online${peer.typing ? " and typing" : ""}`}
            title={peer.displayName}
          >
            {initials(peer.displayName)}
          </Badge>
        ))}
      </div>
    );
  }

  return (
    <div
      className={cn("pointer-events-none absolute inset-0 z-10 overflow-hidden", className)}
      aria-label="Collaborator presence"
    >
      {typingPeers.length > 0 && (
        <div
          role="status"
          className="absolute right-4 top-4 flex max-w-xs flex-wrap items-center justify-end gap-1.5 rounded-xl border border-border bg-surface px-2.5 py-1.5 text-xs text-foreground-muted shadow-sm"
        >
          {typingPeers.length === 1
            ? `${typingPeers[0].displayName} is typing…`
            : `${typingPeers.map((peer) => peer.displayName).join(", ")} are typing…`}
        </div>
      )}
      {cursorPeers.map((peer) => {
        const cursor = peer.cursor;
        if (!cursor) return null;
        const left = cursor.x * viewport.zoom + viewport.x;
        const top = cursor.y * viewport.zoom + viewport.y;
        return (
          <div
            key={`cursor-${peer.connectionId}`}
            className="absolute flex items-start gap-1 transition-transform duration-75 motion-reduce:transition-none"
            style={{ transform: `translate(${left}px, ${top}px)` }}
            aria-label={`${peer.displayName}'s cursor`}
          >
            <MousePointer2 className="size-4 text-info" aria-hidden="true" />
            <Badge variant="info" className="whitespace-nowrap">
              {peer.displayName}
            </Badge>
          </div>
        );
      })}
    </div>
  );
}
