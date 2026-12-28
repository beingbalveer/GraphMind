"use client";

import React, { useCallback, useEffect, useRef, useState } from "react";
import type { Flashcard } from "@graphmind/shared";
import { Layers, Loader2, RefreshCw, ChevronLeft, ChevronRight, ExternalLink } from "lucide-react";
import { Drawer } from "@/components/ui/drawer";
import { Button } from "@/components/ui/button";
import { Surface } from "@/components/ui/surface";
import { InlineFeedback } from "@/components/ui/feedback";
import { listWorkspaceFlashcards } from "@/lib/flashcardApi";

export interface RevisionQueueDrawerProps {
  isOpen: boolean;
  onClose: () => void;
  workspaceId?: string | null;
  /** Navigate to the conversation message that produced the card. */
  onOpenSource?: (nodeId: string) => void;
}

/** Workspace-wide persisted flashcard revision queue (⌘R / Ctrl+R). */
export function RevisionQueueDrawer({
  isOpen,
  onClose,
  workspaceId,
  onOpenSource,
}: RevisionQueueDrawerProps) {
  const [cards, setCards] = useState<Flashcard[]>([]);
  const [index, setIndex] = useState(0);
  const [revealed, setRevealed] = useState(false);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const requestId = useRef(0);

  const load = useCallback(async () => {
    const id = ++requestId.current;
    if (!workspaceId) {
      setCards([]);
      setError(null);
      setLoading(false);
      return;
    }
    setLoading(true);
    setError(null);
    try {
      const next = await listWorkspaceFlashcards(workspaceId);
      if (id !== requestId.current) return;
      setCards(next);
      setIndex(0);
      setRevealed(false);
    } catch (err: unknown) {
      if (id !== requestId.current) return;
      setCards([]);
      setError(
        err instanceof Error
          ? err.message
          : "Could not load your revision queue. Try again.",
      );
    } finally {
      if (id === requestId.current) setLoading(false);
    }
  }, [workspaceId]);

  useEffect(() => {
    if (!isOpen) {
      requestId.current += 1;
      setCards([]);
      setIndex(0);
      setRevealed(false);
      setError(null);
      setLoading(false);
      return;
    }
    void load();
  }, [isOpen, load]);

  const active = cards[index];
  const move = (delta: number) => {
    setIndex((current) => Math.max(0, Math.min(cards.length - 1, current + delta)));
    setRevealed(false);
  };

  return (
    <Drawer
      isOpen={isOpen}
      onClose={onClose}
      title="Revision queue"
      description="Saved flashcards across this workspace"
      icon={<Layers aria-hidden="true" className="size-4" />}
      widthClassName="w-full sm:w-[440px] md:w-[500px]"
    >
      <div className="flex min-h-0 flex-1 flex-col gap-4 p-4">
        {error && (
          <InlineFeedback
            tone="destructive"
            title="Revision queue unavailable"
            action={
              <Button variant="outline" size="sm" onClick={() => void load()}>
                <RefreshCw aria-hidden="true" className="mr-1.5 size-3.5" />
                Retry
              </Button>
            }
          >
            {error}
          </InlineFeedback>
        )}

        {loading ? (
          <div
            role="status"
            aria-live="polite"
            className="flex flex-col items-center justify-center gap-2.5 py-10 text-foreground-muted"
          >
            <Loader2 aria-hidden="true" className="size-5 animate-spin motion-reduce:animate-none" />
            <p className="text-xs">Loading saved flashcards…</p>
          </div>
        ) : active ? (
          <div className="flex min-h-0 flex-1 flex-col gap-4">
            <div className="flex items-center justify-between text-xs text-foreground-muted">
              <span>
                {index + 1} of {cards.length}
              </span>
              {onOpenSource && (
                <Button
                  variant="ghost"
                  size="sm"
                  onClick={() => {
                    onClose();
                    onOpenSource(active.sourceNodeId);
                  }}
                >
                  <ExternalLink aria-hidden="true" className="mr-1.5 size-3.5" />
                  Open source
                </Button>
              )}
            </div>
            <div
              className="h-1 overflow-hidden rounded-full bg-background-secondary"
              role="progressbar"
              aria-label="Revision progress"
              aria-valuemin={1}
              aria-valuemax={cards.length}
              aria-valuenow={index + 1}
            >
              <div
                className="h-full bg-primary transition-all duration-200 motion-reduce:transition-none"
                style={{ width: `${((index + 1) / cards.length) * 100}%` }}
              />
            </div>
            <Surface
              variant="base"
              radius="card"
              className="flex min-h-56 flex-1 flex-col justify-center gap-5 p-6"
            >
              <p className="text-lg font-semibold leading-relaxed text-foreground">
                {active.question}
              </p>
              {revealed ? (
                <div className="border-t border-border-subtle pt-5">
                  <p className="text-sm leading-relaxed text-foreground-muted">
                    {active.answer}
                  </p>
                </div>
              ) : (
                <Button
                  variant="secondary"
                  size="sm"
                  className="self-start"
                  onClick={() => setRevealed(true)}
                >
                  Show answer
                </Button>
              )}
            </Surface>
            <div className="flex items-center justify-between gap-2">
              <Button
                variant="ghost"
                size="sm"
                onClick={() => move(-1)}
                disabled={index === 0}
                aria-label="Previous flashcard"
              >
                <ChevronLeft aria-hidden="true" className="mr-1 size-3.5" />
                Previous
              </Button>
              <Button
                variant="default"
                size="sm"
                onClick={() => move(1)}
                disabled={index === cards.length - 1}
                aria-label="Next flashcard"
              >
                Next
                <ChevronRight aria-hidden="true" className="ml-1 size-3.5" />
              </Button>
            </div>
          </div>
        ) : !loading && !error ? (
          <div className="py-10 text-center text-sm text-foreground-muted">
            No flashcards saved yet. Generate flashcards from an assistant response
            to build your revision queue.
          </div>
        ) : null}
      </div>
    </Drawer>
  );
}
