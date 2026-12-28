"use client";

import React, { useCallback, useEffect, useRef, useState } from "react";
import { Globe, RefreshCw } from "lucide-react";
import { Button } from "@/components/ui/button";
import { InlineFeedback } from "@/components/ui/feedback";
import { enrichNode } from "@/lib/discoveryApi";
import { cn } from "@/lib/utils";

export interface EnrichNodeActionProps {
  workspaceId: string;
  nodeId: string;
  /** Called with the newly created `[Web Source]` sub-branch node id. */
  onEnriched: (nodeId: string) => void | Promise<void>;
  /** Increment to trigger enrichment programmatically (e.g. from the node action menu). */
  autoRunToken?: number;
  showButton?: boolean;
  className?: string;
}

/**
 * Accessible "Enrich this node" action.
 *
 * Uses the shared grounding/search abstraction on the backend. When live
 * search is unconfigured or unavailable the server returns a structured error
 * and creates nothing; this component surfaces that honestly instead of
 * fabricating a source branch.
 */
export function EnrichNodeAction({
  workspaceId,
  nodeId,
  onEnriched,
  autoRunToken = 0,
  showButton = true,
  className,
}: EnrichNodeActionProps) {
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [resultNodeId, setResultNodeId] = useState<string | null>(null);
  const request = useRef(0);
  const lastAutoRun = useRef(0);

  const run = useCallback(async () => {
    if (!workspaceId || !nodeId || loading) return;
    const requestId = ++request.current;
    setLoading(true);
    setError(null);
    setResultNodeId(null);
    try {
      const response = await enrichNode(workspaceId, nodeId);
      if (requestId !== request.current) return;
      setResultNodeId(response.node.id);
      await onEnriched(response.node.id);
    } catch (err) {
      if (requestId !== request.current) return;
      setError(
        err instanceof Error && err.message
          ? err.message
          : "Web enrichment is unavailable. No source node was created."
      );
    } finally {
      if (requestId === request.current) setLoading(false);
    }
  }, [workspaceId, nodeId, loading, onEnriched]);

  useEffect(() => {
    if (!autoRunToken || autoRunToken === lastAutoRun.current) return;
    lastAutoRun.current = autoRunToken;
    void run();
  }, [autoRunToken, run]);

  useEffect(
    () => () => {
      request.current += 1;
    },
    []
  );

  return (
    <div
      className={cn("flex flex-col gap-2", className)}
      data-testid="enrich-node-action"
    >
      {showButton && (
        <Button
          size="sm"
          variant="outline"
          loading={loading}
          loadingLabel="Enriching node"
          aria-label="Enrich this node"
          onClick={() => void run()}
        >
          {!loading && <Globe className="size-3.5" aria-hidden="true" />}
          {loading ? "Enriching…" : "Enrich this node"}
        </Button>
      )}
      {loading && (
        <p role="status" className="text-2xs text-foreground-muted">
          Searching for recent articles and documentation…
        </p>
      )}
      {resultNodeId && !loading && (
        <p role="status" className="text-2xs text-foreground-muted">
          Added a [Web Source] sub-branch.
        </p>
      )}
      {error && (
        <InlineFeedback
          tone="destructive"
          title="Web enrichment unavailable"
          action={
            <Button size="sm" variant="ghost" onClick={() => void run()}>
              <RefreshCw /> Retry
            </Button>
          }
        >
          <span>{error}</span>
          <span className="mt-1 block text-2xs">
            No source node was created; nothing was fabricated.
          </span>
        </InlineFeedback>
      )}
    </div>
  );
}
