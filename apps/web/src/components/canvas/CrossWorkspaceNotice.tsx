"use client";

import React, { useCallback, useEffect, useRef, useState } from "react";
import Link from "next/link";
import { ArrowUpRight, Layers, RefreshCw } from "lucide-react";
import { Button } from "@/components/ui/button";
import {
  crossWorkspaceMatchUrl,
  getCrossWorkspaceMatches,
  type CrossWorkspaceMatch,
} from "@/lib/discoveryApi";
import { cn } from "@/lib/utils";

export interface CrossWorkspaceNoticeProps {
  workspaceId: string;
  nodeId: string;
  className?: string;
}

/**
 * Non-intrusive notice when the active concept/title already exists in another
 * workspace owned by the same user. The backend is strictly owner-scoped and
 * excludes the current workspace; this component hides when there are no matches.
 */
export function CrossWorkspaceNotice({
  workspaceId,
  nodeId,
  className,
}: CrossWorkspaceNoticeProps) {
  const [matches, setMatches] = useState<CrossWorkspaceMatch[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState(false);
  const request = useRef(0);

  const load = useCallback(async () => {
    if (!workspaceId || !nodeId) return;
    const requestId = ++request.current;
    setLoading(true);
    setError(false);
    try {
      const response = await getCrossWorkspaceMatches(workspaceId, nodeId);
      if (requestId !== request.current) return;
      setMatches(response.matches ?? []);
    } catch {
      if (requestId !== request.current) return;
      setMatches([]);
      setError(true);
    } finally {
      if (requestId === request.current) setLoading(false);
    }
  }, [workspaceId, nodeId]);

  useEffect(() => {
    void load();
    return () => {
      request.current += 1;
    };
  }, [load]);

  if (loading) {
    return (
      <div
        role="status"
        aria-label="Checking other workspaces"
        className={cn(
          "pointer-events-auto rounded-xl border border-border-subtle bg-surface px-3 py-2 text-2xs text-foreground-muted",
          className
        )}
      >
        Checking your other workspaces…
      </div>
    );
  }

  if (error) {
    return (
      <div
        role="status"
        className={cn(
          "pointer-events-auto flex items-center justify-between gap-2 rounded-xl border border-border-subtle bg-surface px-3 py-2 text-2xs text-foreground-muted",
          className
        )}
      >
        <span>Could not check your other workspaces.</span>
        <Button size="sm" variant="ghost" onClick={() => void load()}>
          <RefreshCw /> Retry
        </Button>
      </div>
    );
  }

  if (matches.length === 0) return null;
  const visible = matches.slice(0, 3);

  return (
    <aside
      aria-label="Cross-workspace connection"
      data-testid="cross-workspace-notice"
      className={cn(
        "pointer-events-auto flex flex-col gap-2 rounded-xl border border-border bg-surface p-3 text-xs text-foreground shadow-modal",
        className
      )}
    >
      <div className="flex items-center gap-1.5 text-2xs font-semibold uppercase tracking-wide text-foreground-muted">
        <Layers className="size-3.5 shrink-0" />
        Also in your workspaces
      </div>
      <ul className="flex flex-col gap-1.5">
        {visible.map((match) => (
          <li key={`${match.workspaceId}:${match.nodeId ?? match.conceptName}`}>
            <p className="text-xs text-foreground-muted">
              You&apos;ve already explored{" "}
              <span className="font-semibold text-foreground">{match.conceptName}</span> in
              your{" "}
              <span className="font-semibold text-foreground">{match.workspaceName}</span>{" "}
              workspace.
            </p>
            <Link
              href={crossWorkspaceMatchUrl(match)}
              aria-label={`View notes for ${match.conceptName} in ${match.workspaceName}`}
              className="mt-1 inline-flex items-center gap-1 rounded-md text-xs font-medium text-primary underline-offset-4 hover:underline focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring"
            >
              View your notes
              <ArrowUpRight className="size-3.5" aria-hidden="true" />
            </Link>
          </li>
        ))}
      </ul>
      {matches.length > visible.length && (
        <p className="text-2xs text-foreground-muted">
          +{matches.length - visible.length} more matching workspace
          {matches.length - visible.length === 1 ? "" : "s"}
        </p>
      )}
    </aside>
  );
}
