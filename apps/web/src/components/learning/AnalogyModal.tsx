"use client";

import * as React from "react";
import type { AnalogyGenerationConfig, AnalogySet, AnalogyVote } from "@graphmind/shared";
import { Lightbulb, RefreshCw, Sparkles, ThumbsDown, ThumbsUp } from "lucide-react";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { InlineFeedback, EmptyState } from "@/components/ui/feedback";
import { Modal, ModalBody, ModalFooter, ModalHeader } from "@/components/ui/modal";
import { Skeleton } from "@/components/ui/skeleton";
import { Surface } from "@/components/ui/surface";
import {
  clearAnalogyVote,
  generateNodeAnalogies,
  getNodeAnalogies,
  voteAnalogy,
} from "@/lib/learningModesApi";

export interface AnalogyModalProps {
  isOpen: boolean;
  onClose: () => void;
  workspaceId: string;
  nodeId: string;
  sourcePreview?: string;
  generationConfig?: AnalogyGenerationConfig;
  canEdit?: boolean;
}

function errorMessage(error: unknown): string {
  if (error instanceof Error && error.message) return error.message;
  return "Something went wrong while contacting the server.";
}

export function AnalogyModal({
  isOpen,
  onClose,
  workspaceId,
  nodeId,
  sourcePreview = "",
  generationConfig,
  canEdit = true,
}: AnalogyModalProps) {
  const [data, setData] = React.useState<AnalogySet | null>(null);
  const [isLoading, setIsLoading] = React.useState(false);
  const [isGenerating, setIsGenerating] = React.useState(false);
  const [error, setError] = React.useState<string | null>(null);
  const [errorSource, setErrorSource] = React.useState<
    "load" | "generate" | "vote" | null
  >(null);
  const [busyVoteId, setBusyVoteId] = React.useState<string | null>(null);
  const [statusMessage, setStatusMessage] = React.useState<string | null>(null);

  const load = React.useCallback(async () => {
    if (!workspaceId || !nodeId) return;
    setIsLoading(true);
    setError(null);
    setErrorSource(null);
    try {
      const loaded = await getNodeAnalogies(workspaceId, nodeId);
      setData(loaded);
    } catch (err) {
      setError(errorMessage(err));
      setErrorSource("load");
    } finally {
      setIsLoading(false);
    }
  }, [workspaceId, nodeId]);

  React.useEffect(() => {
    if (!isOpen) {
      setData(null);
      setError(null);
      setErrorSource(null);
      setStatusMessage(null);
      setBusyVoteId(null);
      setIsGenerating(false);
      return;
    }
    void load();
  }, [isOpen, load]);

  const handleGenerate = async () => {
    if (!canEdit || isGenerating) return;
    setIsGenerating(true);
    setError(null);
    setErrorSource(null);
    setStatusMessage("Generating analogies…");
    try {
      const generated = await generateNodeAnalogies(
        workspaceId,
        nodeId,
        generationConfig ?? {}
      );
      setData(generated);
      setStatusMessage(
        generated.analogies.length > 0
          ? `Generated ${generated.analogies.length} analogies.`
          : null
      );
    } catch (err) {
      setError(errorMessage(err));
      setErrorSource("generate");
      setStatusMessage(null);
    } finally {
      setIsGenerating(false);
    }
  };

  const handleVote = async (itemId: string, currentVote: AnalogyVote | null | undefined, next: AnalogyVote) => {
    if (!canEdit || busyVoteId) return;
    setBusyVoteId(itemId);
    setError(null);
    setErrorSource(null);
    try {
      if (currentVote === next) {
        await clearAnalogyVote(workspaceId, nodeId, itemId);
        setData((prev) =>
          prev
            ? {
                ...prev,
                analogies: prev.analogies.map((item) =>
                  item.id === itemId ? { ...item, vote: null } : item
                ),
              }
            : prev
        );
        setStatusMessage("Vote removed.");
      } else {
        const updated = await voteAnalogy(workspaceId, nodeId, itemId, next);
        setData(updated);
        setStatusMessage(
          next === "resonated"
            ? "Marked as resonated. Future analogies will favor this framing."
            : "Marked as not resonated. Future analogies will avoid this framing."
        );
      }
    } catch (err) {
      setError(errorMessage(err));
      setErrorSource("vote");
    } finally {
      setBusyVoteId(null);
    }
  };

  const handleRetry = () => {
    if (errorSource === "load") {
      void load();
    } else {
      void handleGenerate();
    }
  };

  const analogies = data?.analogies ?? [];
  const subtlePreview =
    sourcePreview.length > 90 ? `${sourcePreview.slice(0, 90)}…` : sourcePreview;

  return (
    <Modal isOpen={isOpen} onClose={onClose} size="2xl">
      <ModalHeader
        title="Explain with an analogy"
        description={subtlePreview || "Analogies for this answer"}
        icon={<Lightbulb aria-hidden="true" className="size-4" />}
        onClose={onClose}
      />
      <ModalBody className="space-y-4">
        {error && (
          <InlineFeedback
            tone="destructive"
            title={
              errorSource === "load"
                ? "Could not load analogies"
                : "Could not update analogies"
            }
            action={
              <Button
                variant="outline"
                size="sm"
                onClick={handleRetry}
                disabled={errorSource === "load" ? isLoading : !canEdit || isGenerating}
              >
                Retry
              </Button>
            }
          >
            {error}
          </InlineFeedback>
        )}

        <div aria-live="polite" role="status" className="min-h-4 text-xs text-foreground-muted">
          {statusMessage}
        </div>

        {isLoading ? (
          <div className="space-y-3" aria-label="Loading analogies">
            <Skeleton className="h-24 w-full" label="Loading analogy" />
            <Skeleton className="h-24 w-full" label="Loading analogy" />
          </div>
        ) : analogies.length === 0 ? (
          <EmptyState
            icon={<Sparkles aria-hidden="true" className="size-6" />}
            title="No analogies yet"
            description={
              canEdit
                ? "Generate 2–3 analogies from different everyday backgrounds, then vote on which ones resonated."
                : "No analogies have been generated for this answer yet."
            }
            action={
              canEdit ? (
                <Button onClick={handleGenerate} loading={isGenerating} loadingLabel="Generating analogies">
                  Generate analogies
                </Button>
              ) : undefined
            }
          />
        ) : (
          <div className="space-y-3">
            {analogies.map((item, index) => {
              const sharedVote = item.vote === "resonated";
              const dislikedVote = item.vote === "not_resonated";
              return (
                <Surface
                  key={item.id}
                  variant="muted"
                  radius="widget"
                  className="p-4"
                  data-testid={`analogy-card-${index}`}
                >
                  <div className="flex flex-wrap items-start justify-between gap-2">
                    <div className="min-w-0 space-y-1">
                      <Badge variant="secondary">{item.background}</Badge>
                      <h3 className="text-sm font-semibold text-foreground">{item.title}</h3>
                    </div>
                    <div className="flex items-center gap-1.5" role="group" aria-label={`Vote on ${item.title}`}>
                      <Button
                        type="button"
                        variant={sharedVote ? "default" : "outline"}
                        size="xs"
                        aria-pressed={sharedVote}
                        aria-label={`Resonated with ${item.title}`}
                        disabled={!canEdit || busyVoteId === item.id}
                        onClick={() => handleVote(item.id, item.vote, "resonated")}
                      >
                        <ThumbsUp aria-hidden="true" className="size-3" />
                        Resonated
                      </Button>
                      <Button
                        type="button"
                        variant={dislikedVote ? "destructive" : "outline"}
                        size="xs"
                        aria-pressed={dislikedVote}
                        aria-label={`Did not resonate with ${item.title}`}
                        disabled={!canEdit || busyVoteId === item.id}
                        onClick={() => handleVote(item.id, item.vote, "not_resonated")}
                      >
                        <ThumbsDown aria-hidden="true" className="size-3" />
                        Not for me
                      </Button>
                    </div>
                  </div>
                  <p className="mt-2 text-sm leading-relaxed text-foreground">{item.text}</p>
                  {item.explanation && (
                    <p className="mt-2 text-xs leading-relaxed text-foreground-muted">
                      {item.explanation}
                    </p>
                  )}
                </Surface>
              );
            })}
          </div>
        )}
      </ModalBody>
      <ModalFooter>
        {canEdit && analogies.length > 0 && (
          <Button
            variant="outline"
            size="sm"
            onClick={handleGenerate}
            loading={isGenerating}
            loadingLabel="Generating analogies"
          >
            <RefreshCw aria-hidden="true" className="size-3" />
            New analogies
          </Button>
        )}
        <Button variant="ghost" size="sm" onClick={onClose}>
          Close
        </Button>
      </ModalFooter>
    </Modal>
  );
}
