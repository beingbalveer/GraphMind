"use client";

import React, { useCallback, useEffect, useRef, useState } from "react";
import { RefreshCw, Sparkles } from "lucide-react";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { InlineFeedback } from "@/components/ui/feedback";
import { Skeleton } from "@/components/ui/skeleton";
import {
  acceptRelatedConcept,
  getRelatedConcepts,
  type RelatedConceptSuggestion,
} from "@/lib/discoveryApi";
import { cn } from "@/lib/utils";

export interface GhostSuggestionsProps {
  workspaceId: string;
  nodeId: string;
  /** Called with the newly persisted prompt node id after accepting a ghost. */
  onAccepted: (nodeId: string) => void | Promise<void>;
  className?: string;
}

/**
 * Ephemeral ghost-node suggestions for the active assistant response.
 *
 * Nothing is persisted until the user explicitly accepts a suggestion, at
 * which point the backend creates a real `user` prompt node and the host
 * refreshes/selects it.
 */
export function GhostSuggestions({
  workspaceId,
  nodeId,
  onAccepted,
  className,
}: GhostSuggestionsProps) {
  const [suggestions, setSuggestions] = useState<RelatedConceptSuggestion[]>([]);
  const [available, setAvailable] = useState(true);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [acceptingId, setAcceptingId] = useState<string | null>(null);
  const [acceptError, setAcceptError] = useState<string | null>(null);
  const request = useRef(0);

  const load = useCallback(async () => {
    if (!workspaceId || !nodeId) return;
    const requestId = ++request.current;
    setLoading(true);
    setError(null);
    try {
      const data = await getRelatedConcepts(workspaceId, nodeId);
      if (requestId !== request.current) return;
      setSuggestions(data.suggestions ?? []);
      setAvailable(data.available !== false);
    } catch {
      if (requestId !== request.current) return;
      setSuggestions([]);
      setError("Could not load related concepts. Check your connection and retry.");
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

  const handleAccept = useCallback(
    async (suggestion: RelatedConceptSuggestion) => {
      setAcceptingId(suggestion.id);
      setAcceptError(null);
      try {
        const response = await acceptRelatedConcept(workspaceId, nodeId, suggestion.id);
        setSuggestions((current) => current.filter((item) => item.id !== suggestion.id));
        await onAccepted(response.node.id);
      } catch (err) {
        setAcceptError(
          err instanceof Error && err.message
            ? err.message
            : `Could not add “${suggestion.name}” to this workspace.`
        );
      } finally {
        setAcceptingId(null);
      }
    },
    [workspaceId, nodeId, onAccepted]
  );

  return (
    <section
      aria-label="Related concepts"
      data-testid="ghost-suggestions"
      className={cn(
        "pointer-events-auto flex w-full flex-col gap-2.5 rounded-2xl border border-border bg-surface p-3 text-foreground shadow-modal",
        className
      )}
    >
      <header className="flex items-start justify-between gap-2">
        <div className="min-w-0">
          <h3 className="flex items-center gap-1.5 text-xs font-semibold text-foreground">
            <Sparkles className="size-3.5 shrink-0 text-primary" />
            Related concepts
          </h3>
          <p className="mt-0.5 text-2xs text-foreground-muted">
            Unexplored ideas adjacent to this response
          </p>
        </div>
        <Badge variant="outline">Ghost</Badge>
      </header>

      {loading ? (
        <div
          role="status"
          aria-label="Loading related concepts"
          className="flex flex-col gap-2"
        >
          {[0, 1, 2].map((index) => (
            <Skeleton key={index} label="" className="h-12 w-full rounded-xl" />
          ))}
        </div>
      ) : error ? (
        <InlineFeedback
          tone="destructive"
          title="Related concepts unavailable"
          action={
            <Button size="sm" variant="ghost" onClick={() => void load()}>
              <RefreshCw /> Retry
            </Button>
          }
        >
          {error}
        </InlineFeedback>
      ) : !available ? (
        <InlineFeedback
          tone="info"
          title="Related concepts unavailable"
          action={
            <Button size="sm" variant="ghost" onClick={() => void load()}>
              <RefreshCw /> Retry
            </Button>
          }
        >
          Semantic suggestions need an embedding provider. Configure one to discover
          adjacent unexplored concepts.
        </InlineFeedback>
      ) : suggestions.length === 0 ? (
        <p className="rounded-xl border border-dashed border-border bg-background-secondary px-3 py-2.5 text-xs text-foreground-muted">
          No unexplored related concepts are available for this response yet.
        </p>
      ) : (
        <ul className="flex flex-col gap-2" aria-label="Ghost concept suggestions">
          {suggestions.map((suggestion) => (
            <li
              key={suggestion.id}
              className="flex flex-col gap-2 rounded-xl border border-dashed border-border bg-background-secondary p-2.5"
            >
              <div className="min-w-0">
                <div className="flex items-start justify-between gap-2">
                  <p className="min-w-0 text-xs font-semibold text-foreground">
                    {suggestion.name}
                  </p>
                  {suggestion.domain && (
                    <Badge variant="secondary" className="shrink-0">
                      {suggestion.domain}
                    </Badge>
                  )}
                </div>
                {suggestion.description && (
                  <p className="mt-1 line-clamp-2 text-2xs text-foreground-muted">
                    {suggestion.description}
                  </p>
                )}
              </div>
              <div className="flex items-center justify-between gap-2">
                <span className="text-2xs text-foreground-muted">
                  {suggestion.source === "workspace"
                    ? "Tracked in workspace"
                    : "Domain catalog"}
                </span>
                <Button
                  size="sm"
                  variant="outline"
                  loading={acceptingId === suggestion.id}
                  loadingLabel={`Adding ${suggestion.name}`}
                  aria-label={`Explore ${suggestion.name}`}
                  onClick={() => void handleAccept(suggestion)}
                >
                  Explore
                </Button>
              </div>
            </li>
          ))}
        </ul>
      )}

      {acceptError && (
        <InlineFeedback tone="destructive" title="Concept not added">
          {acceptError}
        </InlineFeedback>
      )}

      {!loading && !error && available && suggestions.length > 0 && (
        <p className="text-2xs text-foreground-muted">
          Accepting a ghost creates a real prompt node in this workspace.
        </p>
      )}
    </section>
  );
}
