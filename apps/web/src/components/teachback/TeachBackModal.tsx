"use client";

import * as React from "react";
import type {
  TeachBackEvaluation,
  TeachBackJargonTerm,
  TeachBackSession,
} from "@graphmind/shared";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { InlineFeedback } from "@/components/ui/feedback";
import {
  Modal,
  ModalBody,
  ModalFooter,
  ModalHeader,
} from "@/components/ui/modal";
import { Skeleton } from "@/components/ui/skeleton";
import { Surface } from "@/components/ui/surface";
import { Textarea } from "@/components/ui/textarea";
import {
  completeTeachBackSession,
  evaluateTeachBackSession,
  listTeachBackSessions,
  startTeachBackSession,
  type TeachBackGenerationConfig,
} from "@/lib/teachBackApi";
import {
  CheckCircle2,
  Loader2,
  Presentation,
  RefreshCw,
  Send,
} from "lucide-react";

export interface TeachBackModalProps {
  isOpen: boolean;
  onClose: () => void;
  workspaceId: string;
  nodeId: string;
  sourcePreview?: string;
  generationConfig?: TeachBackGenerationConfig;
  canEdit?: boolean;
}

type FailedAction = "start" | "evaluate" | "complete" | null;

function isForbiddenError(err: unknown): boolean {
  if (
    typeof err === "object" &&
    err !== null &&
    (err as { status?: number }).status === 403
  ) {
    return true;
  }
  if (err instanceof Error) {
    const message = err.message.toLowerCase();
    return (
      message.includes("403") ||
      message.includes("forbidden") ||
      message.includes("viewer role")
    );
  }
  return false;
}

function errorMessage(err: unknown, fallback: string): string {
  if (err instanceof Error && err.message.trim()) return err.message;
  return fallback;
}

function FeedbackList({
  title,
  items,
  emptyText,
}: {
  title: string;
  items: string[];
  emptyText: string;
}) {
  return (
    <div>
      <h3 className="text-xs font-semibold text-foreground">{title}</h3>
      {items.length === 0 ? (
        <p className="mt-1 text-xs text-foreground-muted">{emptyText}</p>
      ) : (
        <ul className="mt-1 list-disc space-y-1 pl-4 text-xs text-foreground-muted">
          {items.map((item, index) => (
            <li key={`${title}-${index}`}>{item}</li>
          ))}
        </ul>
      )}
    </div>
  );
}

function EvaluationFeedback({
  evaluation,
}: {
  evaluation: TeachBackEvaluation;
}) {
  const payload = evaluation.evaluation;
  const verdictLabel =
    payload.verdict === "adequate" ? "Adequate" : "Needs revision";
  return (
    <div className="flex flex-col gap-3">
      <div className="flex flex-wrap items-center gap-2">
        <Badge
          variant={payload.verdict === "adequate" ? "success" : "warning"}
        >
          {verdictLabel}
        </Badge>
        <span className="text-2xs text-foreground-muted">
          Revision {evaluation.revision}
        </span>
      </div>
      <p className="text-sm text-foreground">{payload.summary}</p>
      <div className="grid gap-3 sm:grid-cols-2">
        <FeedbackList
          title="What you got right"
          items={payload.strengths}
          emptyText="No strengths were noted yet."
        />
        <FeedbackList
          title="Gaps"
          items={payload.gaps}
          emptyText="No gaps flagged."
        />
      </div>
      <div>
        <h3 className="text-xs font-semibold text-foreground">
          Jargon to examine
        </h3>
        {payload.jargonTerms.length === 0 ? (
          <p className="mt-1 text-xs text-foreground-muted">
            No jargon flagged.
          </p>
        ) : (
          <ul className="mt-1 list-disc space-y-1 pl-4 text-xs text-foreground-muted">
            {payload.jargonTerms.map((item: TeachBackJargonTerm, index) => (
              <li key={`${item.term}-${index}`}>
                <span className="font-medium text-foreground">
                  {item.term}:
                </span>{" "}
                {item.explanation}
              </li>
            ))}
          </ul>
        )}
      </div>
      <div>
        <h3 className="text-xs font-semibold text-foreground">
          Probing questions
        </h3>
        <ul className="mt-1 list-disc space-y-1 pl-4 text-xs text-foreground-muted">
          {payload.probingQuestions.map((question, index) => (
            <li key={`question-${index}`}>{question}</li>
          ))}
        </ul>
      </div>
    </div>
  );
}

export function TeachBackModal({
  isOpen,
  onClose,
  workspaceId,
  nodeId,
  sourcePreview = "",
  generationConfig,
  canEdit = true,
}: TeachBackModalProps) {
  const [session, setSession] = React.useState<TeachBackSession | null>(null);
  const [explanation, setExplanation] = React.useState("");
  const [fieldError, setFieldError] = React.useState<string | null>(null);
  const [isLoading, setIsLoading] = React.useState(false);
  const [loadError, setLoadError] = React.useState<string | null>(null);
  const [error, setError] = React.useState<string | null>(null);
  const [failedAction, setFailedAction] = React.useState<FailedAction>(null);
  const [isStarting, setIsStarting] = React.useState(false);
  const [isEvaluating, setIsEvaluating] = React.useState(false);
  const [isCompleting, setIsCompleting] = React.useState(false);
  const [isForbidden, setIsForbidden] = React.useState(false);
  const [reloadToken, setReloadToken] = React.useState(0);

  const readOnly = !canEdit || isForbidden;
  const textareaId = React.useId();
  const completeHintId = React.useId();

  const truncatedPreview = React.useMemo(() => {
    if (!sourcePreview) return "";
    return sourcePreview.length > 80
      ? `${sourcePreview.slice(0, 80)}…`
      : sourcePreview;
  }, [sourcePreview]);

  React.useEffect(() => {
    if (!isOpen || !workspaceId || !nodeId) {
      setSession(null);
      setExplanation("");
      setFieldError(null);
      setIsLoading(false);
      setLoadError(null);
      setError(null);
      setFailedAction(null);
      setIsStarting(false);
      setIsEvaluating(false);
      setIsCompleting(false);
      setIsForbidden(false);
      return;
    }

    const controller = new AbortController();
    setIsLoading(true);
    setLoadError(null);
    setError(null);
    setFailedAction(null);
    setIsForbidden(false);
    setFieldError(null);
    setExplanation("");

    const load = async () => {
      try {
        const loaded = await listTeachBackSessions(
          workspaceId,
          nodeId,
          controller.signal
        );
        if (controller.signal.aborted) return;
        const latest = loaded[0] ?? null;
        setSession(latest);
        if (latest?.latestEvaluation) {
          setExplanation(latest.latestEvaluation.explanation);
        }
      } catch (err: unknown) {
        if (controller.signal.aborted) return;
        setLoadError(
          errorMessage(err, "Failed to load teach-back sessions. Try again.")
        );
      } finally {
        if (!controller.signal.aborted) {
          setIsLoading(false);
        }
      }
    };

    void load();
    return () => controller.abort();
  }, [isOpen, workspaceId, nodeId, reloadToken]);

  const handleStart = async () => {
    if (readOnly || isStarting) return;
    setIsStarting(true);
    setError(null);
    setFailedAction(null);
    try {
      const created = await startTeachBackSession(workspaceId, nodeId);
      setSession(created);
      setExplanation("");
      setFieldError(null);
    } catch (err: unknown) {
      if (isForbiddenError(err)) {
        setIsForbidden(true);
        setError(null);
        setFailedAction(null);
      } else {
        setError(errorMessage(err, "Could not start a teach-back session."));
        setFailedAction("start");
      }
    } finally {
      setIsStarting(false);
    }
  };

  const submitEvaluation = async (text: string) => {
    if (!session || readOnly || isEvaluating) return;
    const trimmed = text.trim();
    if (!trimmed) {
      setFieldError("Write your explanation before asking for feedback.");
      return;
    }
    if (trimmed.length > 8000) {
      setFieldError("Explanation must be 8,000 characters or fewer.");
      return;
    }
    setFieldError(null);
    setIsEvaluating(true);
    setError(null);
    setFailedAction(null);
    try {
      const evaluation = await evaluateTeachBackSession(
        workspaceId,
        nodeId,
        session.id,
        {
          explanation: trimmed,
          ...generationConfig,
        }
      );
      setSession((previous) => {
        if (!previous || previous.id !== session.id) return previous;
        const evaluations = [
          ...previous.evaluations.filter((item) => item.id !== evaluation.id),
          evaluation,
        ].sort((a, b) => a.revision - b.revision);
        const latest = evaluations[evaluations.length - 1] ?? null;
        return {
          ...previous,
          evaluations,
          latestEvaluation: latest,
          canComplete:
            previous.status === "active" &&
            latest !== null &&
            latest.adequate,
          updatedAt: evaluation.createdAt,
        };
      });
      setExplanation(evaluation.explanation);
    } catch (err: unknown) {
      if (isForbiddenError(err)) {
        setIsForbidden(true);
        setError(null);
        setFailedAction(null);
      } else {
        setError(
          errorMessage(err, "Could not evaluate your explanation. Try again.")
        );
        setFailedAction("evaluate");
      }
    } finally {
      setIsEvaluating(false);
    }
  };

  const handleSubmit = (event: React.FormEvent<HTMLFormElement>) => {
    event.preventDefault();
    void submitEvaluation(explanation);
  };

  const handleComplete = async () => {
    if (!session || readOnly || isCompleting || !session.canComplete) return;
    setIsCompleting(true);
    setError(null);
    setFailedAction(null);
    try {
      const completed = await completeTeachBackSession(
        workspaceId,
        nodeId,
        session.id
      );
      setSession(completed);
    } catch (err: unknown) {
      if (isForbiddenError(err)) {
        setIsForbidden(true);
        setError(null);
        setFailedAction(null);
      } else {
        setError(
          errorMessage(err, "Could not complete the teach-back session.")
        );
        setFailedAction("complete");
      }
    } finally {
      setIsCompleting(false);
    }
  };

  const handleRetry = () => {
    if (failedAction === "start") {
      void handleStart();
    } else if (failedAction === "evaluate") {
      void submitEvaluation(explanation);
    } else if (failedAction === "complete") {
      void handleComplete();
    }
  };

  const latestEvaluation = session?.latestEvaluation ?? null;
  const isBusy = isEvaluating || isCompleting || isStarting;

  return (
    <Modal
      isOpen={isOpen}
      onClose={isBusy ? () => {} : onClose}
      size="2xl"
      className="max-h-[90vh]"
    >
      <ModalHeader
        title="Teach it back"
        description={
          truncatedPreview || "Explain this topic in your own words"
        }
        icon={<Presentation className="size-4" />}
        onClose={isBusy ? undefined : onClose}
      />
      <ModalBody className="flex flex-col gap-4">
        {readOnly && (
          <InlineFeedback tone="info" title="Read-only access">
            You can review teach-back feedback here, but starting or revising a
            teach-back needs editor access to this workspace.
          </InlineFeedback>
        )}

        {error && (
          <InlineFeedback
            tone="destructive"
            title="Teach-back error"
            action={
              failedAction ? (
                <Button
                  variant="outline"
                  size="sm"
                  onClick={handleRetry}
                  disabled={isBusy}
                >
                  <RefreshCw className="mr-1.5 size-3.5" />
                  Retry
                </Button>
              ) : undefined
            }
          >
            {error}
          </InlineFeedback>
        )}

        {isLoading ? (
          <div
            role="status"
            aria-live="polite"
            className="flex flex-col gap-3"
            data-testid="teach-back-loading-state"
          >
            <Skeleton
              label="Loading teach-back sessions"
              className="h-4 w-44 rounded-lg"
            />
            <Skeleton
              label=""
              aria-hidden="true"
              className="h-24 w-full rounded-xl"
            />
            <p className="text-xs text-foreground-muted">
              Loading teach-back sessions…
            </p>
          </div>
        ) : loadError ? (
          <InlineFeedback
            tone="destructive"
            title="Could not load teach-back"
            action={
              <Button
                variant="outline"
                size="sm"
                onClick={() => setReloadToken((value) => value + 1)}
              >
                <RefreshCw className="mr-1.5 size-3.5" />
                Retry
              </Button>
            }
          >
            {loadError}
          </InlineFeedback>
        ) : !session ? (
          <Surface
            variant="base"
            radius="card"
            className="flex flex-col items-center gap-2 p-6 text-center"
          >
            <Presentation
              aria-hidden="true"
              className="size-6 text-foreground-muted"
            />
            <h3 className="text-sm font-semibold text-foreground">
              Explain this topic in your own words
            </h3>
            <p className="max-w-md text-xs text-foreground-muted">
              Teaching it back exposes gaps that rereading hides. Write your
              explanation, then get structured feedback on what is right,
              jargon to examine, gaps, and probing questions you can revise.
            </p>
            {readOnly ? (
              <p className="text-xs text-foreground-muted">
                You have view-only access. An editor or workspace owner can
                start a teach-back session.
              </p>
            ) : (
              <Button
                size="sm"
                onClick={() => void handleStart()}
                disabled={isStarting}
              >
                {isStarting ? "Starting…" : "Start teach-back"}
              </Button>
            )}
          </Surface>
        ) : (
          <div className="flex flex-col gap-4">
            <div className="flex flex-wrap items-center gap-2">
              <Badge
                variant={
                  session.status === "completed" ? "success" : "secondary"
                }
              >
                {session.status === "completed" ? "Completed" : "In progress"}
              </Badge>
              {latestEvaluation && (
                <Badge
                  variant={
                    latestEvaluation.adequate ? "success" : "warning"
                  }
                >
                  {latestEvaluation.evaluation.verdict === "adequate"
                    ? "Adequate"
                    : "Needs revision"}
                </Badge>
              )}
            </div>

            {latestEvaluation ? (
              <section
                aria-label="Latest evaluation"
                aria-live="polite"
                data-testid="teach-back-latest-evaluation"
              >
                <Surface variant="base" radius="card" className="p-4">
                  <EvaluationFeedback evaluation={latestEvaluation} />
                </Surface>
              </section>
            ) : (
              <p className="text-sm text-foreground-muted">
                Write how this topic works in your own words, as if teaching a
                teammate. You will get structured feedback and can revise until
                it is adequate.
              </p>
            )}

            {session.status === "active" && !readOnly && (
              <form onSubmit={handleSubmit} className="flex flex-col gap-2">
                <label
                  htmlFor={textareaId}
                  className="text-xs font-medium text-foreground"
                >
                  {latestEvaluation
                    ? "Revise your explanation"
                    : "Your explanation"}
                </label>
                <Textarea
                  id={textareaId}
                  value={explanation}
                  onChange={(event) => {
                    setExplanation(event.target.value);
                    if (fieldError) setFieldError(null);
                  }}
                  placeholder="Explain this topic simply, in your own words…"
                  className="min-h-28"
                  maxLength={8000}
                  disabled={isEvaluating || isCompleting}
                  invalid={Boolean(fieldError)}
                  errorMessage={fieldError ?? undefined}
                />
                <div className="flex flex-wrap items-center justify-between gap-2">
                  <span className="text-2xs text-foreground-muted">
                    {explanation.length} / 8000 characters
                  </span>
                  <Button
                    type="submit"
                    size="sm"
                    disabled={isEvaluating || isCompleting}
                  >
                    {isEvaluating ? (
                      <>
                        <Loader2 className="mr-1.5 size-3.5 animate-spin" />
                        Checking explanation…
                      </>
                    ) : (
                      <>
                        <Send className="mr-1.5 size-3.5" />
                        {latestEvaluation ? "Evaluate revision" : "Get feedback"}
                      </>
                    )}
                  </Button>
                </div>
                {isEvaluating && (
                  <p
                    role="status"
                    aria-live="polite"
                    className="text-xs text-foreground-muted"
                  >
                    Checking your explanation…
                  </p>
                )}
              </form>
            )}

            {session.status === "active" && readOnly && (
              <p className="text-xs text-foreground-muted">
                An editor or workspace owner must submit revisions.
              </p>
            )}

            {session.status === "active" ? (
              !readOnly && (
                <Surface
                  variant="base"
                  radius="widget"
                  className="flex flex-col gap-2 p-3"
                >
                  <p className="text-xs font-semibold text-foreground">
                    Finish this teach-back
                  </p>
                  <p className="text-2xs text-foreground-muted">
                    Marking complete records evidence for this explanation only.
                    It does not claim topic or concept mastery.
                  </p>
                  <div className="flex flex-wrap items-center gap-2">
                    <Button
                      variant="default"
                      size="sm"
                      onClick={() => void handleComplete()}
                      disabled={
                        !session.canComplete || isEvaluating || isCompleting
                      }
                      aria-describedby={
                        !session.canComplete ? completeHintId : undefined
                      }
                    >
                      {isCompleting
                        ? "Completing…"
                        : "Mark teach-back complete"}
                    </Button>
                    {!session.canComplete && (
                      <span
                        id={completeHintId}
                        className="text-2xs text-foreground-muted"
                      >
                        Available after an Adequate evaluation with no gaps or
                        jargon flagged.
                      </span>
                    )}
                  </div>
                </Surface>
              )
            ) : (
              <Surface
                variant="base"
                radius="widget"
                className="flex flex-col gap-2 p-3"
              >
                <div className="flex items-center gap-2">
                  <CheckCircle2
                    aria-hidden="true"
                    className="size-4 text-success"
                  />
                  <p className="text-sm font-medium text-foreground">
                    Teach-back completed
                  </p>
                </div>
                <p className="text-xs text-foreground-muted">
                  This records evidence for your explanation only. It does not
                  mark the topic or concept as mastered.
                </p>
                {!readOnly && (
                  <div>
                    <Button
                      size="sm"
                      variant="outline"
                      onClick={() => void handleStart()}
                      disabled={isStarting}
                    >
                      {isStarting ? "Starting…" : "Start another session"}
                    </Button>
                  </div>
                )}
              </Surface>
            )}

            {session.evaluations.length > 0 && (
              <section
                aria-label="Revision history"
                className="flex flex-col gap-2 border-t border-border-subtle pt-3"
              >
                <h3 className="text-xs font-semibold text-foreground">
                  Revision history
                </h3>
                <ol className="flex flex-col gap-2">
                  {[...session.evaluations]
                    .sort((a, b) => a.revision - b.revision)
                    .map((evaluation) => (
                      <li
                        key={evaluation.id}
                        className="rounded-xl border border-border-subtle bg-background-secondary p-3"
                      >
                        <div className="flex flex-wrap items-center justify-between gap-2">
                          <div className="flex items-center gap-2">
                            <span className="text-xs font-semibold text-foreground">
                              Revision {evaluation.revision}
                            </span>
                            <Badge
                              variant={
                                evaluation.adequate ? "success" : "warning"
                              }
                            >
                              {evaluation.adequate
                                ? "Adequate"
                                : "Needs revision"}
                            </Badge>
                          </div>
                          <span className="text-2xs text-foreground-muted">
                            {evaluation.evaluation.gaps.length} gaps ·{" "}
                            {evaluation.evaluation.jargonTerms.length} jargon
                          </span>
                        </div>
                        <p className="mt-2 whitespace-pre-wrap text-xs text-foreground-muted">
                          {evaluation.explanation}
                        </p>
                        <p className="mt-1 text-xs text-foreground">
                          {evaluation.evaluation.summary}
                        </p>
                      </li>
                    ))}
                </ol>
              </section>
            )}
          </div>
        )}
      </ModalBody>
      <ModalFooter>
        <Button
          variant="outline"
          size="sm"
          onClick={onClose}
          disabled={isBusy}
        >
          Close
        </Button>
      </ModalFooter>
    </Modal>
  );
}
