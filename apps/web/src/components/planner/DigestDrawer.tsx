"use client";

import React, { useCallback, useEffect, useState } from "react";
import Link from "next/link";
import { Bell, BookOpen, CircleHelp, Lightbulb, Sparkles } from "lucide-react";
import { Badge } from "@/components/ui/badge";
import { Button, buttonVariants } from "@/components/ui/button";
import { Drawer } from "@/components/ui/drawer";
import { InlineFeedback } from "@/components/ui/feedback";
import { IconButton } from "@/components/ui/icon-button";
import { Surface } from "@/components/ui/surface";
import { cn } from "@/lib/utils";
import { safeGetItem, safeSetItem } from "@/lib/storage";
import {
  buildChatUrl,
  buildNodeUrl,
  buildWorkspaceUrl,
} from "@/lib/urls";
import {
  dismissTodayDigest,
  getTodayDigest,
  type DailyDigest,
  type PlannerTargetRef,
} from "@/lib/plannerApi";

function utcToday(): string {
  return new Date().toISOString().slice(0, 10);
}

function dismissStorageKey(workspaceId: string): string {
  return `graphmind_digest_dismissed_v1:${workspaceId}`;
}

function targetHref(workspaceId: string, target: PlannerTargetRef): string {
  if (target.chatId && target.nodeId) {
    return buildNodeUrl(workspaceId, target.chatId, target.nodeId);
  }
  if (target.chatId && target.sourceNodeId) {
    return buildNodeUrl(workspaceId, target.chatId, target.sourceNodeId);
  }
  if (target.chatId) {
    return buildChatUrl(workspaceId, target.chatId);
  }
  return buildWorkspaceUrl(workspaceId);
}

export interface DigestDrawerProps {
  workspaceId: string;
  isOpen: boolean;
  onClose: () => void;
  digest: DailyDigest | null;
  loading: boolean;
  error: string | null;
  dismissing: boolean;
  onRetry: () => void;
  onDismiss: () => void;
}

/**
 * Controlled daily revision digest drawer. Rendered through the shared Drawer
 * primitive so it works on every workspace surface with keyboard dismissal.
 */
export function DigestDrawer({
  workspaceId,
  isOpen,
  onClose,
  digest,
  loading,
  error,
  dismissing,
  onRetry,
  onDismiss,
}: DigestDrawerProps) {
  const [selectedOptionId, setSelectedOptionId] = useState<string | null>(null);
  const [revealed, setRevealed] = useState(false);

  useEffect(() => {
    setSelectedOptionId(null);
    setRevealed(false);
  }, [digest?.id]);

  const quiz = digest?.payload.quiz ?? null;
  const chosen = quiz?.options.find((option) => option.id === selectedOptionId);

  return (
    <Drawer
      isOpen={isOpen}
      onClose={onClose}
      title="Daily revision digest"
      description={digest ? `${digest.digestDate} · ${digest.dailyMinutes} min daily habit` : undefined}
      icon={<Bell className="size-4" aria-hidden="true" />}
    >
      <div className="min-h-0 flex-1 overflow-y-auto p-4">
        {loading && !digest ? (
          <p role="status" className="text-sm text-foreground-muted">
            Loading today&apos;s digest…
          </p>
        ) : error && !digest ? (
          <InlineFeedback
            tone="destructive"
            title="Could not load today's digest"
            action={
              <Button size="sm" variant="secondary" onClick={onRetry}>
                Retry
              </Button>
            }
          >
            {error}
          </InlineFeedback>
        ) : digest ? (
          <div className="space-y-4">
            {error && (
              <InlineFeedback tone="destructive" title="Could not complete that action">
                {error}
              </InlineFeedback>
            )}
            {digest.dismissed && (
              <p className="text-xs text-foreground-muted">
                Dismissed for today — you can still review the digest.
              </p>
            )}

            <section aria-labelledby="digest-concepts-heading" className="space-y-2">
              <div className="flex items-center gap-2">
                <BookOpen className="size-4 text-primary" aria-hidden="true" />
                <h3 id="digest-concepts-heading" className="text-sm font-semibold text-foreground">
                  Review these concepts
                </h3>
              </div>
              {digest.payload.concepts.length === 0 ? (
                <p className="text-sm text-foreground-muted">
                  No concepts are due for review yet. Add concepts from your lessons to see them here.
                </p>
              ) : (
                <div className="space-y-2">
                  {digest.payload.concepts.map((concept) => (
                    <Surface key={concept.conceptId} variant="base" radius="widget" className="p-3">
                      <div className="flex items-start justify-between gap-2">
                        <h4 className="text-sm font-medium text-foreground">{concept.name}</h4>
                        <Badge variant="secondary">{concept.masteryLevel}</Badge>
                      </div>
                      {concept.description && (
                        <p className="mt-1 text-sm text-foreground-muted">{concept.description}</p>
                      )}
                      <p className="mt-1 text-xs text-foreground-muted">{concept.reason}</p>
                      <div className="mt-2">
                        <Link
                          href={targetHref(workspaceId, concept.targetRef)}
                          className={buttonVariants({ variant: "secondary", size: "sm" })}
                        >
                          Review concept
                        </Link>
                      </div>
                    </Surface>
                  ))}
                </div>
              )}
            </section>

            <section aria-labelledby="digest-quiz-heading" className="space-y-2">
              <div className="flex items-center gap-2">
                <CircleHelp className="size-4 text-primary" aria-hidden="true" />
                <h3 id="digest-quiz-heading" className="text-sm font-semibold text-foreground">
                  Quick quiz
                </h3>
              </div>
              {!quiz ? (
                <p className="text-sm text-foreground-muted">
                  No quiz is available yet. Add a flashcard or concept to unlock one.
                </p>
              ) : (
                <Surface variant="base" radius="widget" className="space-y-3 p-3">
                  <div className="flex items-center justify-between gap-2">
                    <p className="text-sm text-foreground">{quiz.question}</p>
                    <Badge variant="secondary">
                      {quiz.sourceKind === "flashcard" ? "Flashcard" : "Concept"}
                    </Badge>
                  </div>
                  {quiz.mode === "choices" ? (
                    <div className="space-y-2">
                      {quiz.options.map((option) => (
                        <Button
                          key={option.id}
                          type="button"
                          variant={selectedOptionId === option.id ? "secondary" : "outline"}
                          size="sm"
                          className="h-auto min-h-7 w-full justify-start whitespace-normal py-1.5 text-left"
                          aria-pressed={selectedOptionId === option.id}
                          disabled={selectedOptionId !== null}
                          onClick={() => setSelectedOptionId(option.id)}
                        >
                          {option.text}
                        </Button>
                      ))}
                      {chosen && (
                        <InlineFeedback
                          tone={chosen.isCorrect ? "success" : "destructive"}
                          title={chosen.isCorrect ? "Correct" : "Not quite"}
                        >
                          {chosen.isCorrect
                            ? quiz.answer
                            : `The answer is: ${quiz.answer}`}
                        </InlineFeedback>
                      )}
                    </div>
                  ) : (
                    <div className="space-y-2">
                      {revealed ? (
                        <InlineFeedback tone="info" title="Answer">
                          {quiz.answer}
                        </InlineFeedback>
                      ) : (
                        <Button variant="secondary" size="sm" onClick={() => setRevealed(true)}>
                          Reveal answer
                        </Button>
                      )}
                    </div>
                  )}
                  <div>
                    <Link
                      href={targetHref(workspaceId, quiz.targetRef)}
                      className={buttonVariants({ variant: "ghost", size: "sm" })}
                    >
                      Open source
                    </Link>
                  </div>
                </Surface>
              )}
            </section>

            <section aria-labelledby="digest-insight-heading" className="space-y-2">
              <div className="flex items-center gap-2">
                <Lightbulb className="size-4 text-primary" aria-hidden="true" />
                <h3 id="digest-insight-heading" className="text-sm font-semibold text-foreground">
                  Connecting insight
                </h3>
              </div>
              {!digest.payload.insight ? (
                <p className="text-sm text-foreground-muted">
                  Track at least two concepts to see a connecting insight.
                </p>
              ) : (
                <Surface variant="base" radius="widget" className="space-y-2 p-3">
                  <div className="flex items-start gap-2">
                    <Sparkles className="mt-0.5 size-4 shrink-0 text-primary" aria-hidden="true" />
                    <h4 className="text-sm font-medium text-foreground">
                      {digest.payload.insight.title}
                    </h4>
                  </div>
                  <p className="text-sm text-foreground-muted">{digest.payload.insight.body}</p>
                  <div>
                    <Link
                      href={targetHref(workspaceId, digest.payload.insight.targetRef)}
                      className={buttonVariants({ variant: "secondary", size: "sm" })}
                    >
                      Open connection
                    </Link>
                  </div>
                </Surface>
              )}
            </section>

            <div className="flex items-center justify-between gap-2 border-t border-border-subtle pt-4">
              {digest.dismissed ? (
                <p className="text-xs text-foreground-muted">Dismissed for today</p>
              ) : (
                <Button
                  variant="secondary"
                  size="sm"
                  loading={dismissing}
                  loadingLabel="Dismissing digest"
                  onClick={onDismiss}
                >
                  Dismiss for today
                </Button>
              )}
            </div>
          </div>
        ) : null}
      </div>
    </Drawer>
  );
}

export interface DigestBellProps {
  workspaceId: string;
  className?: string;
}

/**
 * Daily revision digest notification bell with an unread indicator. The digest
 * is fetched lazily when the bell opens so ordinary workspace surfaces do not
 * issue speculative requests on mount.
 */
export function DigestBell({ workspaceId, className }: DigestBellProps) {
  const [isOpen, setIsOpen] = useState(false);
  const [digest, setDigest] = useState<DailyDigest | null>(null);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [dismissing, setDismissing] = useState(false);
  const [dismissedDate, setDismissedDate] = useState<string | null>(() =>
    safeGetItem(dismissStorageKey(workspaceId)),
  );

  useEffect(() => {
    setDigest(null);
    setError(null);
    setIsOpen(false);
    setDismissedDate(safeGetItem(dismissStorageKey(workspaceId)));
  }, [workspaceId]);

  const hasUnread = dismissedDate !== utcToday();

  const load = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      const result = await getTodayDigest(workspaceId);
      if (result && typeof result.id === "string" && result.payload) {
        setDigest(result);
        if (result.dismissed) {
          setDismissedDate(result.digestDate);
          safeSetItem(dismissStorageKey(workspaceId), result.digestDate);
        }
      } else {
        setError("Today's digest could not be loaded.");
      }
    } catch (err) {
      setError(err instanceof Error ? err.message : "Today's digest could not be loaded.");
    } finally {
      setLoading(false);
    }
  }, [workspaceId]);

  const open = useCallback(() => {
    setIsOpen(true);
    void load();
  }, [load]);

  const dismiss = useCallback(async () => {
    if (!digest || dismissing) return;
    setDismissing(true);
    setError(null);
    try {
      const result = await dismissTodayDigest(workspaceId);
      setDigest(result);
      setDismissedDate(result.digestDate);
      safeSetItem(dismissStorageKey(workspaceId), result.digestDate);
    } catch (err) {
      setError(
        err instanceof Error ? err.message : "Could not dismiss today's digest.",
      );
    } finally {
      setDismissing(false);
    }
  }, [digest, dismissing, workspaceId]);

  return (
    <>
      <IconButton
        label={
          hasUnread
            ? "Open daily revision digest (new)"
            : "Open daily revision digest"
        }
        tooltip="Daily revision digest"
        onClick={open}
        className={cn("shrink-0", className)}
      >
        <span className="relative flex items-center justify-center">
          <Bell aria-hidden="true" className="size-4" />
          {hasUnread && (
            <span
              data-testid="digest-unread-dot"
              aria-hidden="true"
              className="absolute -right-1 -top-1 size-2 rounded-full bg-primary"
            />
          )}
        </span>
      </IconButton>
      <DigestDrawer
        workspaceId={workspaceId}
        isOpen={isOpen}
        onClose={() => setIsOpen(false)}
        digest={digest}
        loading={loading}
        error={error}
        dismissing={dismissing}
        onRetry={() => void load()}
        onDismiss={() => void dismiss()}
      />
    </>
  );
}
