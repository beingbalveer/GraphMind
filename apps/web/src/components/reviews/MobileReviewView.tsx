"use client";

import React, { useCallback, useEffect, useRef, useState } from "react";
import { useRouter } from "next/navigation";
import {
  ArrowLeft,
  CheckCircle2,
  ChevronLeft,
  ChevronRight,
  Eye,
  Layers,
  RefreshCw,
} from "lucide-react";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { EmptyState, InlineFeedback } from "@/components/ui/feedback";
import { Skeleton } from "@/components/ui/skeleton";
import { Surface } from "@/components/ui/surface";
import { buildWorkspaceUrl } from "@/lib/urls";
import {
  gradeMobileReviewCard,
  loadMobileReviewQueue,
  type MobileReviewCard,
  type MobileReviewQueue,
  type MobileReviewRating,
} from "@/lib/mobileReviewApi";

const RATING_OPTIONS: Array<{
  rating: MobileReviewRating;
  label: string;
  shortcut: string;
}> = [
  { rating: "again", label: "Again", shortcut: "1" },
  { rating: "hard", label: "Hard", shortcut: "2" },
  { rating: "good", label: "Good", shortcut: "3" },
  { rating: "easy", label: "Easy", shortcut: "4" },
];

const SHORTCUT_TO_RATING: Record<string, MobileReviewRating> = {
  "1": "again",
  "2": "hard",
  "3": "good",
  "4": "easy",
};

function formatInterval(intervalDays: number | null): string {
  if (intervalDays === null || !Number.isFinite(intervalDays) || intervalDays <= 0) {
    return "soon";
  }
  if (intervalDays < 1) {
    const hours = Math.max(1, Math.round(intervalDays * 24));
    return `${hours} ${hours === 1 ? "hour" : "hours"}`;
  }
  const days = Math.round(intervalDays);
  return `${days} ${days === 1 ? "day" : "days"}`;
}

function isTypingTarget(target: EventTarget | null): boolean {
  if (!(target instanceof HTMLElement)) return false;
  const tag = target.tagName;
  return (
    tag === "INPUT" ||
    tag === "TEXTAREA" ||
    tag === "SELECT" ||
    target.isContentEditable
  );
}

function isNativeActionTarget(target: EventTarget | null): boolean {
  if (!(target instanceof HTMLElement)) return false;
  const tag = target.tagName;
  return tag === "BUTTON" || tag === "A" || isTypingTarget(target);
}

export interface MobileReviewViewProps {
  workspaceId: string;
}

export function MobileReviewView({ workspaceId }: MobileReviewViewProps) {
  const router = useRouter();
  const [queue, setQueue] = useState<MobileReviewQueue | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [index, setIndex] = useState(0);
  const [revealed, setRevealed] = useState(false);
  const [grading, setGrading] = useState<MobileReviewRating | null>(null);
  const [gradeError, setGradeError] = useState<string | null>(null);
  const [feedback, setFeedback] = useState<string | null>(null);
  const requestRef = useRef(0);

  const loadQueue = useCallback(async () => {
    const requestId = ++requestRef.current;
    setLoading(true);
    setError(null);
    setGradeError(null);
    setFeedback(null);
    try {
      const result = await loadMobileReviewQueue(workspaceId);
      if (requestId !== requestRef.current) return;
      setQueue(result);
      setIndex(0);
      setRevealed(false);
    } catch (err) {
      if (requestId !== requestRef.current) return;
      setError(
        err instanceof Error
          ? err.message
          : "Could not load your review cards. Please try again.",
      );
    } finally {
      if (requestId === requestRef.current) setLoading(false);
    }
  }, [workspaceId]);

  useEffect(() => {
    setQueue(null);
    void loadQueue();
    return () => {
      requestRef.current += 1;
    };
  }, [loadQueue]);

  const cards = queue?.cards ?? [];
  const current: MobileReviewCard | null = cards[index] ?? null;

  useEffect(() => {
    setRevealed(false);
    setGradeError(null);
  }, [current?.id]);

  const goBack = useCallback(() => {
    router.push(buildWorkspaceUrl(workspaceId));
  }, [router, workspaceId]);

  const handleGrade = useCallback(
    async (rating: MobileReviewRating) => {
      if (!current || grading || !queue?.gradingAvailable) return;
      setGrading(rating);
      setGradeError(null);
      setFeedback(null);
      try {
        const result = await gradeMobileReviewCard(workspaceId, current.id, rating);
        setQueue((previous) => {
          if (!previous) return previous;
          const remaining = previous.cards.filter((card) => card.id !== current.id);
          return {
            ...previous,
            cards: remaining,
            counts: {
              due: Math.max(0, previous.counts.due - 1),
              overdue: Math.max(
                0,
                previous.counts.overdue - (current.overdueDays > 0 ? 1 : 0),
              ),
              total: previous.counts.total,
            },
          };
        });
        setIndex((previousIndex) => {
          const nextIndex = Math.min(previousIndex, Math.max(0, cards.length - 2));
          return Math.max(0, nextIndex);
        });
        setRevealed(false);
        setFeedback(
          `Rated ${rating}. Next review in ${formatInterval(result.intervalDays)}.`,
        );
      } catch (err) {
        setGradeError(
          err instanceof Error ? err.message : "Could not save that rating.",
        );
      } finally {
        setGrading(null);
      }
    },
    [current, grading, queue?.gradingAvailable, workspaceId, cards.length],
  );

  useEffect(() => {
    const onKeyDown = (event: KeyboardEvent) => {
      if (isTypingTarget(event.target) || !current) return;
      if (event.key === " " || event.key === "Enter") {
        if (isNativeActionTarget(event.target)) return;
        if (!revealed) {
          event.preventDefault();
          setRevealed(true);
        }
        return;
      }
      if (event.key === "ArrowLeft" && index > 0) {
        event.preventDefault();
        setIndex((value) => Math.max(0, value - 1));
        return;
      }
      if (event.key === "ArrowRight" && index < cards.length - 1) {
        event.preventDefault();
        setIndex((value) => Math.min(cards.length - 1, value + 1));
        return;
      }
      if (queue?.gradingAvailable && revealed && !grading) {
        const rating = SHORTCUT_TO_RATING[event.key];
        if (rating) {
          event.preventDefault();
          void handleGrade(rating);
        }
      }
    };
    window.addEventListener("keydown", onKeyDown);
    return () => window.removeEventListener("keydown", onKeyDown);
  }, [current, revealed, index, cards.length, queue?.gradingAvailable, grading, handleGrade]);

  const counts = queue?.counts;

  return (
    <div className="min-h-dvh w-full overflow-x-hidden bg-background text-foreground">
      <header className="sticky top-0 z-20 flex h-13 w-full items-center gap-2 border-b border-border-subtle bg-background px-2 sm:px-4">
        <Button
          type="button"
          variant="ghost"
          size="icon"
          onClick={goBack}
          aria-label="Back to workspace"
          className="min-h-11 min-w-11 shrink-0"
        >
          <ArrowLeft className="size-4" aria-hidden="true" />
        </Button>
        <div className="min-w-0 flex-1">
          <h1 className="truncate text-base font-semibold text-foreground">
            Mobile Review
          </h1>
          <p className="truncate text-xs text-foreground-muted">
            Quick flashcard review, no canvas
          </p>
        </div>
        <Button
          type="button"
          variant="ghost"
          size="icon"
          onClick={() => void loadQueue()}
          aria-label="Refresh review queue"
          disabled={loading}
          className="min-h-11 min-w-11 shrink-0"
        >
          <RefreshCw className="size-4" aria-hidden="true" />
        </Button>
      </header>

      <main className="mx-auto w-full max-w-xl px-3 pb-8 pt-4 sm:px-4">
        <section aria-label="Today's review counts" className="mb-4">
          <dl className="grid grid-cols-3 gap-2">
            <Surface variant="muted" radius="widget" className="min-w-0 p-3 text-center">
              <dt className="text-xs text-foreground-muted">Due today</dt>
              <dd
                data-testid="mobile-review-due-count"
                className="mt-1 text-xl font-semibold text-foreground"
              >
                {loading && !counts ? "—" : (counts?.due ?? 0)}
              </dd>
            </Surface>
            <Surface variant="muted" radius="widget" className="min-w-0 p-3 text-center">
              <dt className="text-xs text-foreground-muted">Overdue</dt>
              <dd
                data-testid="mobile-review-overdue-count"
                className="mt-1 text-xl font-semibold text-foreground"
              >
                {loading && !counts ? "—" : (counts?.overdue ?? 0)}
              </dd>
            </Surface>
            <Surface variant="muted" radius="widget" className="min-w-0 p-3 text-center">
              <dt className="text-xs text-foreground-muted">Total cards</dt>
              <dd
                data-testid="mobile-review-total-count"
                className="mt-1 text-xl font-semibold text-foreground"
              >
                {loading && !counts ? "—" : (counts?.total ?? 0)}
              </dd>
            </Surface>
          </dl>
        </section>

        <div aria-live="polite" className="space-y-3">
          {feedback ? (
            <InlineFeedback tone="success" title="Review saved">
              {feedback}
            </InlineFeedback>
          ) : null}
        </div>

        {gradeError ? (
          <InlineFeedback tone="destructive" title="Rating not saved" className="mb-3">
            {gradeError}
          </InlineFeedback>
        ) : null}

        {loading ? (
          <Surface variant="base" radius="card" className="space-y-3 p-4">
            <Skeleton label="Loading review cards" className="h-4 w-1/3 rounded-lg" />
            <Skeleton label="" aria-hidden="true" className="h-6 w-4/5 rounded-lg" />
            <Skeleton label="" aria-hidden="true" className="h-24 w-full rounded-xl" />
            <Skeleton label="" aria-hidden="true" className="h-11 w-full rounded-lg" />
          </Surface>
        ) : error ? (
          <InlineFeedback
            tone="destructive"
            title="Could not load reviews"
            action={
              <Button
                type="button"
                variant="outline"
                onClick={() => void loadQueue()}
                className="min-h-11"
              >
                Retry
              </Button>
            }
          >
            {error}
          </InlineFeedback>
        ) : !current ? (
          <EmptyState
            icon={<CheckCircle2 className="size-6" aria-hidden="true" />}
            title={counts && counts.total > 0 ? "Review session complete" : "No review cards yet"}
            description={
              counts && counts.total > 0
                ? "You have cleared the cards due right now. Come back when more cards are scheduled."
                : "Generate flashcards from a conversation in this workspace and they will appear here for review."
            }
            action={
              <Button type="button" variant="outline" onClick={goBack} className="min-h-11">
                Back to workspace
              </Button>
            }
          />
        ) : (
          <section aria-label="Review card" className="space-y-3">
            <div className="flex flex-wrap items-center justify-between gap-2">
              <Badge variant="secondary" className="gap-1">
                <Layers className="size-3" aria-hidden="true" />
                Card {index + 1} of {cards.length}
              </Badge>
              <div className="flex flex-wrap items-center gap-1.5">
                {current.overdueDays > 0 ? (
                  <Badge variant="destructive">Overdue {current.overdueDays}d</Badge>
                ) : current.isDue ? (
                  <Badge variant="warning">Due now</Badge>
                ) : null}
              </div>
            </div>

            <div
              role="progressbar"
              aria-label="Review progress"
              aria-valuemin={0}
              aria-valuemax={cards.length}
              aria-valuenow={index + 1}
              className="h-1.5 w-full overflow-hidden rounded-full bg-background-secondary"
            >
              <div
                className="h-full rounded-full bg-primary transition-[width] motion-reduce:transition-none"
                style={{ width: `${(cards.length ? ((index + 1) / cards.length) * 100 : 0).toFixed(1)}%` }}
              />
            </div>

            <Surface variant="raised" radius="card" className="min-w-0 p-4 sm:p-5">
              <p className="text-xs font-semibold uppercase tracking-wide text-foreground-muted">
                Question
              </p>
              <h2 className="mt-2 break-words text-lg font-medium leading-snug text-foreground">
                {current.question}
              </h2>

              {!revealed ? (
                <Button
                  type="button"
                  onClick={() => setRevealed(true)}
                  className="mt-4 min-h-11 w-full gap-2"
                >
                  <Eye className="size-4" aria-hidden="true" />
                  Show answer
                </Button>
              ) : (
                <div className="mt-4 space-y-3">
                  <div className="rounded-xl border border-border-subtle bg-background-secondary p-3">
                    <p className="text-xs font-semibold uppercase tracking-wide text-foreground-muted">
                      Answer
                    </p>
                    <p className="mt-1.5 whitespace-pre-wrap break-words text-sm leading-relaxed text-foreground">
                      {current.answer}
                    </p>
                  </div>
                  {current.sourceExcerpt ? (
                    <p className="border-l-2 border-border pl-3 text-xs italic text-foreground-muted break-words">
                      {current.sourceExcerpt}
                    </p>
                  ) : null}
                </div>
              )}
            </Surface>

            {queue?.gradingAvailable && revealed ? (
              <Surface variant="base" radius="widget" className="p-3">
                <p className="mb-2 text-xs font-medium text-foreground-muted">
                  How well did you recall this? Keys 1–4
                </p>
                <div className="grid grid-cols-2 gap-2">
                  {RATING_OPTIONS.map((option) => (
                    <Button
                      key={option.rating}
                      type="button"
                      variant={option.rating === "again" ? "destructive" : "outline"}
                      onClick={() => void handleGrade(option.rating)}
                      loading={grading === option.rating}
                      disabled={grading !== null}
                      aria-label={`${option.label} (${option.shortcut})`}
                      className="min-h-11 w-full gap-1.5"
                    >
                      {option.label}
                      <span className="text-2xs opacity-70">{option.shortcut}</span>
                    </Button>
                  ))}
                </div>
              </Surface>
            ) : null}

            <div className="flex items-center gap-2">
              <Button
                type="button"
                variant="outline"
                onClick={() => setIndex((value) => Math.max(0, value - 1))}
                disabled={index === 0}
                aria-label="Previous card"
                className="min-h-11 flex-1 gap-1.5"
              >
                <ChevronLeft className="size-4" aria-hidden="true" />
                Previous
              </Button>
              <Button
                type="button"
                variant="outline"
                onClick={() =>
                  setIndex((value) => Math.min(cards.length - 1, value + 1))
                }
                disabled={index >= cards.length - 1}
                aria-label="Next card"
                className="min-h-11 flex-1 gap-1.5"
              >
                Next
                <ChevronRight className="size-4" aria-hidden="true" />
              </Button>
            </div>
          </section>
        )}
      </main>
    </div>
  );
}
