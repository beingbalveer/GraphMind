"use client";

import React, { useEffect, useMemo, useState } from "react";
import { useRouter } from "next/navigation";
import type { DecayAlert } from "@graphmind/shared";
import { Button } from "@/components/ui/button";
import { Badge } from "@/components/ui/badge";
import { Surface } from "@/components/ui/surface";
import { safeGetItem, safeSetItem } from "@/lib/storage";
import { buildCanvasUrl, buildReviewUrl } from "@/lib/urls";
import { cn } from "@/lib/utils";

export interface DecayNudgeProps {
  workspaceId: string;
  alerts: DecayAlert[];
  className?: string;
  /** Optional day key override for deterministic tests; defaults to UTC day. */
  today?: string;
}

const STORAGE_PREFIX = "graphmind_decay_nudge_dismissed_v1";

/**
 * Gentle, dismissible daily reminder for the most-decayed source node.
 * Dismissal is remembered per workspace, UTC day, and alert fingerprint so it
 * never repeats for the same alert set on the same day and never sends push
 * or email notifications.
 */
export function DecayNudge({ workspaceId, alerts, className, today }: DecayNudgeProps) {
  const router = useRouter();
  const dayKey = today ?? new Date().toISOString().slice(0, 10);
  const fingerprint = useMemo(
    () =>
      alerts
        .map((alert) => alert.nodeId)
        .sort()
        .join("|"),
    [alerts]
  );
  const storageKey = `${STORAGE_PREFIX}:${workspaceId}:${dayKey}:${fingerprint}`;
  const [dismissed, setDismissed] = useState(
    () => safeGetItem(storageKey) === "1"
  );

  useEffect(() => {
    setDismissed(safeGetItem(storageKey) === "1");
  }, [storageKey]);

  if (alerts.length === 0 || dismissed) return null;

  const primary = alerts[0];
  const days = Math.max(1, Math.round(primary.daysSinceReview));
  const excerpt = primary.excerpt || "a saved concept";
  const deepLink = primary.chatId
    ? buildCanvasUrl(workspaceId, primary.chatId, { node: primary.nodeId })
    : buildReviewUrl(workspaceId);

  const handleDismiss = () => {
    safeSetItem(storageKey, "1");
    setDismissed(true);
  };

  return (
    <Surface
      variant="raised"
      radius="widget"
      role="status"
      aria-live="polite"
      data-testid="decay-nudge"
      className={cn(
        "flex max-w-sm items-start gap-3 border-warning/30 bg-surface p-3 text-sm shadow-sm",
        className
      )}
    >
      <div className="min-w-0 flex-1 space-y-1.5">
        <div className="flex flex-wrap items-center gap-2">
          <p className="text-sm font-medium text-foreground">
            Time for a quick review
          </p>
          {alerts.length > 1 && (
            <Badge variant="secondary">+{alerts.length - 1} more</Badge>
          )}
        </div>
        <p className="text-xs text-foreground-muted">
          You haven&apos;t revisited “{excerpt}” in {days}{" "}
          {days === 1 ? "day" : "days"}. Quick review?
        </p>
        <div className="flex items-center gap-2 pt-0.5">
          <Button
            variant="secondary"
            size="sm"
            onClick={() => router.push(deepLink)}
          >
            Review now
          </Button>
          <Button variant="ghost" size="sm" onClick={handleDismiss}>
            Dismiss
          </Button>
        </div>
      </div>
    </Surface>
  );
}
