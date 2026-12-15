"use client";

import React, { useCallback, useEffect, useRef, useState } from "react";
import { useRouter } from "next/navigation";
import type {
  ReviewQueueCard,
  ReviewQueueResponse,
  ReviewRating,
} from "@graphmind/shared";
import { CheckCircle2, Eye, RotateCcw } from "lucide-react";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { InlineFeedback } from "@/components/ui/feedback";
import { EmptyState } from "@/components/ui/feedback";
import { Skeleton } from "@/components/ui/skeleton";
import { Surface } from "@/components/ui/surface";
import { useReviewSummary } from "@/hooks/useReviewSummary";
import { ApiError } from "@/lib/apiClient";
import {
  getReviewQueue,
  gradeReviewCard,
  notifyReviewUpdated,
} from "@/lib/reviewApi";
import { buildCanvasUrl } from "@/lib/urls";

const RATING_OPTIONS: Array<{
  rating: ReviewRating;
  label: string;
  shortcut: string;
  hint: string;
}> = [
  { rating: "again", label: "Again", shortcut: "1", hint: "Forgot" },
  { rating: "hard", label: "Hard", shortcut: "2", hint: "Struggled" },
  { rating: "good", label: "Good", shortcut: "3", hint: "Recalled" },
  { rating: "easy", label: "Easy", shortcut: "4", hint: "Instant" },
];

const SHORTCUT_TO_RATING: Record<string, ReviewRating> = {
  "1": "again",
  "2": "hard",
  "3": "good",
  "4": "easy",
};

function formatInterval(intervalDays: number): string {
  if (!Number.isFinite(intervalDays) || intervalDays <= 0) return "less than a day";
  if (intervalDays < 1) {
    const hours = Math.max(1, Math.round(intervalDays * 24));
    return `${hours} ${hours === 1 ? "hour" : "hours"}`;
  }
  const days = Math.round(intervalDays);
  if (days >= 7) {
    const weeks = Math.round(days / 7);
    return `${days} days (~${weeks} ${weeks === 1 ? "week" : "weeks"})`;
  }
  return `${days} ${days === 1 ? "day" : "days"}`;
}

function formatDueDate(iso: string): string {
  const date = new Date(iso);
  if (Number.isNaN(date.getTime())) return iso;
  return date.toLocaleDateString("en-US", {
    month: "short",
    day: "numeric",
    year: "numeric",
    timeZone: "UTC",
  });
}

function isEditableTarget(target: EventTarget | null): boolean {
  if (!(target instanceof HTMLElement)) return false;
  const tag = target.tagName;
  return (
    tag === "INPUT" ||
    tag === "TEXTAREA" ||
    tag === "SELECT" ||
    target.isContentEditable
  );
}

export interface ReviewWorkspaceViewProps {
  workspaceId: string;
}

export function ReviewWorkspaceView({ workspaceId }: ReviewWorkspaceViewProps) {
  const router = useRouter();
  const { summary } = useReviewSummary(workspaceId);
  const [cards, setCards] = useState<ReviewQueueCard[]>([]);
  const [queueMeta, setQueueMeta] = useState<
    Pick<ReviewQueueResponse, "total" | "dueToday" | "overdue"> | null
  >(null);
  const [queueLoading, setQueueLoading] = useState(true);
  const [queueError, setQueueError] = useState<string | null>(null);
  const [revealed, setRevealed] = useState(false);
  const [gradingRating, setGradingRating] = useState<ReviewRating | null>(null);
  const [readOnly, setReadOnly] = useState(false);
  const [feedback, setFeedback] = useState<string | null>(null);
  const [gradeError, setGradeError] = useState<string | null>(null);
  const requestIdRef = useRef(0);
  const scopeRef = useRef(workspaceId);
  scopeRef.current = workspaceId;

  const loadQueue = useCallback(async (): Promise<void> => {
    const target = scopeRef.current;
    if (!target) {
      setQueueLoading(false);
      return;
    }
    const requestId = ++requestIdRef.current;
    setQueueLoading(true);
    setQueueError(null);
    try {
      const response = await getReviewQueue(target, { limit: 100, offset: 0 });
      if (requestId !== requestIdRef.current || scopeRef.current !== target) return;
      setCards(Array.isArray(response?.items) ? response.items : []);
      setQueueMeta({
        total: response?.total ?? 0,
        dueToday: response?.dueToday ?? 0,
        overdue: response?.overdue ?? 0,
      });
    } catch (err) {
      if (requestId !== requestIdRef.current || scopeRef.current !== target) return;
      setQueueError(
        err instanceof Error
          ? err.message
          : "Could not load your review queue. Please try again."
      );
    } finally {
      if (requestId === requestIdRef.current && scopeRef.current === target) {
        setQueueLoading(false);
      }
    }
  }, []);

  useEffect(() => {
    setCards([]);
    setQueueMeta(null);
    setRevealed(false);
    setFeedback(null);
    setGradeError(null);
    setReadOnly(false);
    void loadQueue();
    return () => {
      requestIdRef.current += 1;
    };
  }, [workspaceId, loadQueue]);

  const current = cards[0] ?? null;

  useEffect(() => {
    setRevealed(false);
  }, [current?.id]);

  const handleGrade = useCallback(
    async (rating: ReviewRating) => {
      if (!current || gradingRating !== null || readOnly) return;
      const gradedId = current.id;
      setGradingRating(rating);
      setGradeError(null);
      setFeedback(null);
      try {
        const result = await gradeReviewCard(workspaceId, gradedId, rating);
        if (scopeRef.current !== workspaceId) return;
        setCards((previous) => previous.filter((card) => card.id !== gradedId));
        const wasOverdue = current.overdueDays > 0;
        setQueueMeta((previous) =>
          previous
            ? {
                total: Math.max(0, previous.total - 1),
                dueToday: Math.max(0, previous.dueToday - 1),
                overdue: Math.max(0, previous.overdue - (wasOverdue ? 1 : 0)),
              }
            : previous
        );
        setRevealed(false);
        setFeedback(
          `Rated ${rating}. Next review in ${formatInterval(result.intervalDays)} (${formatDueDate(result.nextDueAt)}).`
        );
        notifyReviewUpdated();
        if (cards.length <= 1) {
          void loadQueue();
        }
      } catch (err) {
        if (scopeRef.current !== workspaceId) return;
        if (
          (err instanceof ApiError && err.status === 403) ||
          (typeof err === "object" &&
            err !== null &&
            "status" in err &&
            (err as { status?: number }).status === 403)
        ) {
          setReadOnly(true);
          setGradeError(
            "Viewer access: you can read the review queue but cannot grade cards."
          );
        } else {
          setGradeError(
            err instanceof Error
              ? err.message
              : "Could not save your grade. Please try again."
          );
        }
      } finally {
        if (scopeRef.current === workspaceId) {
          setGradingRating(null);
        }
      }
    },
    [cards.length, current, gradingRating, loadQueue, readOnly, workspaceId]
  );

  useEffect(() => {
    if (!current) return;
    const handleKeyDown = (event: KeyboardEvent) => {
      if (event.metaKey || event.ctrlKey || event.altKey) return;
      if (isEditableTarget(event.target)) return;
      if (event.key === " " || event.key === "Enter") {
        if (
          event.target instanceof HTMLElement &&
          event.target.closest("button, a, [role='button']")
        ) {
          return;
        }
        if (!revealed) {
          event.preventDefault();
          setRevealed(true);
        }
        return;
      }
      if (!revealed || readOnly || gradingRating !== null) return;
      const rating = SHORTCUT_TO_RATING[event.key];
      if (rating) {
        event.preventDefault();
        void handleGrade(rating);
      }
    };
    window.addEventListener("keydown", handleKeyDown);
    return () => window.removeEventListener("keydown", handleKeyDown);
  }, [current, gradingRating, handleGrade, readOnly, revealed]);

  const dueToday = summary?.dueToday ?? queueMeta?.dueToday ?? 0;
  const overdue = summary?.overdue ?? queueMeta?.overdue ?? 0;
  const reviewedToday = summary?.reviewedToday ?? 0;
  const remaining = queueMeta?.total ?? cards.length;
  const overdueness =
    current && current.overdueDays > 0
      ? Math.max(1, Math.round(current.overdueDays))
      : 0;

  return (
    <main className="h-full w-full overflow-y-auto bg-background">
      <div className="mx-auto w-full max-w-3xl space-y-5 px-5 py-8 sm:px-8 sm:py-10">
        <div className="space-y-2">
          <p className="text-xs text-foreground-subtle">Spaced repetition</p>
          <h1 className="font-roadmap-display text-2xl font-normal leading-tight text-foreground sm:text-roadmap-title">
            Review Today
          </h1>
          <p className="reading-text max-w-2xl text-reading-foreground">
            Cards are scheduled with FSRS so each review lands just before you
            forget. Rate your recall honestly to update the next due date.
          </p>
        </div>

        <div className="grid grid-cols-2 gap-3 sm:grid-cols-4">
          <Surface variant="base" radius="widget" className="p-3">
            <p className="text-xs text-foreground-subtle">Due today</p>
            <p className="mt-1 text-xl font-medium text-foreground">{dueToday}</p>
          </Surface>
          <Surface variant="base" radius="widget" className="p-3">
            <p className="text-xs text-foreground-subtle">Overdue</p>
            <p className="mt-1 text-xl font-medium text-foreground">{overdue}</p>
          </Surface>
          <Surface variant="base" radius="widget" className="p-3">
            <p className="text-xs text-foreground-subtle">Reviewed today</p>
            <p className="mt-1 text-xl font-medium text-foreground">{reviewedToday}</p>
          </Surface>
          <Surface variant="base" radius="widget" className="p-3">
            <p className="text-xs text-foreground-subtle">At risk of forgetting</p>
            <p className="mt-1 text-xl font-medium text-foreground">
              {summary?.atRisk ?? 0}
            </p>
          </Surface>
        </div>

        {queueError && cards.length === 0 ? (
          <InlineFeedback
            tone="destructive"
            title="Could not load the review queue"
            action={
              <Button variant="secondary" size="sm" onClick={() => void loadQueue()}>
                Retry
              </Button>
            }
          >
            {queueError}
          </InlineFeedback>
        ) : null}

        {queueLoading && cards.length === 0 && !queueError ? (
          <Surface variant="base" radius="card" className="space-y-3 p-6">
            <Skeleton label="Loading review queue" className="h-4 w-28 rounded-lg" />
            <Skeleton label="" aria-hidden="true" className="h-4 w-3/4 rounded-lg" />
            <Skeleton label="" aria-hidden="true" className="h-24 w-full rounded-xl" />
          </Surface>
        ) : null}

        {!queueLoading && cards.length === 0 && !queueError ? (
          <EmptyState
            icon={<CheckCircle2 aria-hidden="true" className="size-8" />}
            title="All caught up"
            description="No cards are due right now. New flashcards and scheduled reviews will appear here when they are due."
          />
        ) : null}

        {current ? (
          <Surface
            variant="base"
            radius="card"
            className="space-y-4 p-5 sm:p-6"
            data-testid="review-card"
          >
            <div className="flex flex-wrap items-center justify-between gap-2">
              <div className="flex flex-wrap items-center gap-2">
                {current.isNew ? (
                  <Badge variant="info">New card</Badge>
                ) : (
                  <Badge variant="secondary">
                    {current.isDue ? "Due" : "Scheduled today"}
                  </Badge>
                )}
                {overdueness > 0 && (
                  <Badge variant="warning">
                    Overdue by {overdueness} {overdueness === 1 ? "day" : "days"}
                  </Badge>
                )}
              </div>
              <span className="text-xs text-foreground-subtle">
                {remaining} {remaining === 1 ? "card" : "cards"} remaining
              </span>
            </div>

            <div className="space-y-2">
              <p className="text-xs font-medium uppercase tracking-wide text-foreground-subtle">
                Question
              </p>
              <p className="text-lg font-medium leading-snug text-foreground">
                {current.question}
              </p>
            </div>

            {!revealed ? (
              <div className="flex flex-wrap items-center gap-3">
                <Button
                  variant="secondary"
                  onClick={() => setRevealed(true)}
                  aria-expanded={false}
                  aria-controls="review-answer"
                >
                  <Eye aria-hidden="true" /> Show answer
                </Button>
                <span className="text-xs text-foreground-subtle">
                  or press Space / Enter
                </span>
              </div>
            ) : (
              <div id="review-answer" className="space-y-4 border-t border-border-subtle pt-4">
                <div className="space-y-2">
                  <p className="text-xs font-medium uppercase tracking-wide text-foreground-subtle">
                    Answer
                  </p>
                  <p className="reading-text whitespace-pre-wrap text-reading-foreground">
                    {current.answer}
                  </p>
                </div>

                {(current.sourceExcerpt || current.chatId) && (
                  <div className="flex flex-wrap items-start justify-between gap-2 rounded-xl border border-border-subtle bg-background-secondary p-3">
                    <div className="min-w-0 flex-1 space-y-1">
                      <p className="text-xs font-medium text-foreground-muted">Source</p>
                      {current.sourceExcerpt && (
                        <p className="line-clamp-2 text-xs text-foreground-muted">
                          {current.sourceExcerpt}
                        </p>
                      )}
                    </div>
                    {current.chatId && (
                      <Button
                        variant="outline"
                        size="sm"
                        onClick={() =>
                          router.push(
                            buildCanvasUrl(workspaceId, current.chatId!, {
                              node: current.sourceNodeId,
                            })
                          )
                        }
                      >
                        Open source
                      </Button>
                    )}
                  </div>
                )}

                <div className="space-y-2" aria-label="Grade recall">
                  <p className="text-xs text-foreground-subtle">
                    How well did you remember?
                  </p>
                  <div className="grid grid-cols-2 gap-2 sm:grid-cols-4">
                    {RATING_OPTIONS.map((option) => (
                      <Button
                        key={option.rating}
                        variant="outline"
                        className="h-auto flex-col items-start gap-0.5 py-2 text-left"
                        disabled={gradingRating !== null || readOnly}
                        loading={gradingRating === option.rating}
                        aria-label={`${option.label} (${option.shortcut}) — ${option.hint}`}
                        onClick={() => void handleGrade(option.rating)}
                      >
                        <span className="flex w-full items-center justify-between gap-2">
                          <span className="text-sm font-medium text-foreground">
                            {option.label}
                          </span>
                          <span className="text-2xs text-foreground-subtle">
                            {option.shortcut}
                          </span>
                        </span>
                        <span className="text-2xs font-normal text-foreground-muted">
                          {option.hint}
                        </span>
                      </Button>
                    ))}
                  </div>
                </div>
              </div>
            )}
          </Surface>
        ) : null}

        {gradeError && (
          <InlineFeedback
            tone={readOnly ? "warning" : "destructive"}
            title={
              readOnly ? "Read-only review access" : "Could not save your grade"
            }
          >
            {gradeError}
          </InlineFeedback>
        )}

        {feedback && (
          <p role="status" aria-live="polite" className="text-sm text-foreground-muted">
            <RotateCcw aria-hidden="true" className="mr-1.5 inline size-3.5" />
            {feedback}
          </p>
        )}
      </div>
    </main>
  );
}
