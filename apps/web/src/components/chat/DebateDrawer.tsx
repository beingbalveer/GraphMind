"use client";

import * as React from "react";
import type {
  DebateSession,
  DebateSide,
  DebateViewpoint,
} from "@graphmind/shared";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Drawer } from "@/components/ui/drawer";
import { InlineFeedback } from "@/components/ui/feedback";
import { Skeleton } from "@/components/ui/skeleton";
import { Surface } from "@/components/ui/surface";
import { Textarea } from "@/components/ui/textarea";
import {
  exitDebateSession,
  listDebateSessions,
  startDebateSession,
  submitDebateTurn,
  summarizeDebateSession,
} from "@/lib/debateApi";
import { CheckCircle2, RefreshCw, Send, Swords } from "lucide-react";

export interface DebateDrawerProps {
  isOpen: boolean;
  onClose: () => void;
  workspaceId: string;
  nodeId?: string;
  topic?: string;
  sourcePreview?: string;
  canEdit?: boolean;
}

type FailedAction = "start" | "turn" | "summarize" | "exit" | null;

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

function truncate(text: string, maxLength: number): string {
  if (text.length <= maxLength) return text;
  return `${text.slice(0, maxLength)}…`;
}

const SPEAKER_LABEL: Record<string, string> = {
  learner: "You",
  opponent: "Opponent steelman",
  moderator: "Moderator",
};

function ViewpointCard({
  viewpoint,
  isLearnerSide,
}: {
  viewpoint: DebateViewpoint;
  isLearnerSide: boolean;
}) {
  return (
    <Surface variant="base" radius="widget" className="flex flex-col gap-2 p-3">
      <div className="flex flex-wrap items-center gap-1.5">
        <Badge variant={viewpoint.side === "a" ? "info" : "warning"}>
          Side {viewpoint.side.toUpperCase()}
        </Badge>
        {isLearnerSide && <Badge variant="success">Your side</Badge>}
      </div>
      <h4 className="text-sm font-semibold text-foreground">
        {viewpoint.title}
      </h4>
      <p className="text-xs text-foreground-muted">{viewpoint.thesis}</p>
      <ul className="list-disc space-y-1 pl-4 text-xs text-foreground-muted">
        {viewpoint.keyArguments.map((argument, index) => (
          <li key={`${viewpoint.side}-${index}`}>{argument}</li>
        ))}
      </ul>
    </Surface>
  );
}

export function DebateDrawer({
  isOpen,
  onClose,
  workspaceId,
  nodeId,
  topic,
  sourcePreview = "",
  canEdit = true,
}: DebateDrawerProps) {
  const [session, setSession] = React.useState<DebateSession | null>(null);
  const [selectedSide, setSelectedSide] = React.useState<DebateSide | null>(null);
  const [argument, setArgument] = React.useState("");
  const [fieldError, setFieldError] = React.useState<string | null>(null);
  const [isLoading, setIsLoading] = React.useState(false);
  const [loadError, setLoadError] = React.useState<string | null>(null);
  const [error, setError] = React.useState<string | null>(null);
  const [failedAction, setFailedAction] = React.useState<FailedAction>(null);
  const [isStarting, setIsStarting] = React.useState(false);
  const [isSubmitting, setIsSubmitting] = React.useState(false);
  const [isSummarizing, setIsSummarizing] = React.useState(false);
  const [isExiting, setIsExiting] = React.useState(false);
  const [isForbidden, setIsForbidden] = React.useState(false);
  const [reloadToken, setReloadToken] = React.useState(0);

  const readOnly = !canEdit || isForbidden;
  const textareaId = React.useId();

  const descriptionPreview = React.useMemo(() => {
    const preview = sourcePreview || topic || "";
    if (!preview) return "Structured opposing-viewpoint practice";
    return truncate(preview, 80);
  }, [sourcePreview, topic]);

  React.useEffect(() => {
    if (!isOpen || !workspaceId || (!nodeId && !topic)) {
      setSession(null);
      setSelectedSide(null);
      setArgument("");
      setFieldError(null);
      setIsLoading(false);
      setLoadError(null);
      setError(null);
      setFailedAction(null);
      setIsStarting(false);
      setIsSubmitting(false);
      setIsSummarizing(false);
      setIsExiting(false);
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
    setArgument("");
    setSelectedSide(null);

    const load = async () => {
      try {
        const loaded = await listDebateSessions(
          workspaceId,
          nodeId,
          controller.signal
        );
        if (controller.signal.aborted) return;
        const latest =
          loaded.find((item) => item.status === "active") ??
          loaded[0] ??
          null;
        setSession(latest);
        setSelectedSide(latest?.learnerSide ?? null);
      } catch (err: unknown) {
        if (controller.signal.aborted) return;
        setLoadError(
          errorMessage(err, "Failed to load debate sessions. Try again.")
        );
      } finally {
        if (!controller.signal.aborted) {
          setIsLoading(false);
        }
      }
    };

    void load();
    return () => controller.abort();
  }, [isOpen, workspaceId, nodeId, topic, reloadToken]);

  const isBusy = isStarting || isSubmitting || isSummarizing || isExiting;

  const handleStart = async () => {
    if (readOnly || isStarting || (!nodeId && !topic)) return;
    setIsStarting(true);
    setError(null);
    setFailedAction(null);
    try {
      const created = await startDebateSession(
        workspaceId,
        nodeId ? { nodeId } : { topic: topic ?? "" }
      );
      setSession(created);
      setSelectedSide(created.learnerSide ?? null);
      setArgument("");
      setFieldError(null);
    } catch (err: unknown) {
      if (isForbiddenError(err)) {
        setIsForbidden(true);
        setError(null);
        setFailedAction(null);
      } else {
        setError(errorMessage(err, "Could not start a debate session."));
        setFailedAction("start");
      }
    } finally {
      setIsStarting(false);
    }
  };

  const submitTurn = async (text: string) => {
    if (!session || readOnly || isSubmitting || session.status !== "active") {
      return;
    }
    const trimmed = text.trim();
    if (!trimmed) {
      setFieldError("Write your argument before submitting.");
      return;
    }
    if (trimmed.length > 8000) {
      setFieldError("Argument must be 8,000 characters or fewer.");
      return;
    }
    if (!session.learnerSide && !selectedSide) {
      setFieldError("Choose the side you want to argue before submitting.");
      return;
    }
    setFieldError(null);
    setIsSubmitting(true);
    setError(null);
    setFailedAction(null);
    try {
      const updated = await submitDebateTurn(workspaceId, session.id, {
        content: trimmed,
        ...(session.learnerSide ? {} : { side: selectedSide ?? undefined }),
      });
      setSession(updated);
      setSelectedSide(updated.learnerSide ?? selectedSide);
      setArgument("");
    } catch (err: unknown) {
      if (isForbiddenError(err)) {
        setIsForbidden(true);
        setError(null);
        setFailedAction(null);
      } else {
        setError(
          errorMessage(err, "Could not submit your argument. Try again.")
        );
        setFailedAction("turn");
      }
    } finally {
      setIsSubmitting(false);
    }
  };

  const handleSubmit = (event: React.FormEvent<HTMLFormElement>) => {
    event.preventDefault();
    void submitTurn(argument);
  };

  const handleSummarize = async () => {
    if (!session || readOnly || isBusy || session.status !== "active") return;
    setIsSummarizing(true);
    setError(null);
    setFailedAction(null);
    try {
      const updated = await summarizeDebateSession(workspaceId, session.id);
      setSession(updated);
    } catch (err: unknown) {
      if (isForbiddenError(err)) {
        setIsForbidden(true);
        setError(null);
        setFailedAction(null);
      } else {
        setError(
          errorMessage(err, "Could not summarize the debate session.")
        );
        setFailedAction("summarize");
      }
    } finally {
      setIsSummarizing(false);
    }
  };

  const handleExit = async () => {
    if (!session || readOnly || isBusy || session.status !== "active") return;
    setIsExiting(true);
    setError(null);
    setFailedAction(null);
    try {
      const updated = await exitDebateSession(workspaceId, session.id);
      setSession(updated);
    } catch (err: unknown) {
      if (isForbiddenError(err)) {
        setIsForbidden(true);
        setError(null);
        setFailedAction(null);
      } else {
        setError(errorMessage(err, "Could not exit the debate session."));
        setFailedAction("exit");
      }
    } finally {
      setIsExiting(false);
    }
  };

  const handleRetry = () => {
    if (failedAction === "start") {
      void handleStart();
    } else if (failedAction === "turn") {
      void submitTurn(argument);
    } else if (failedAction === "summarize") {
      void handleSummarize();
    } else if (failedAction === "exit") {
      void handleExit();
    }
  };

  const learnerSide = session?.learnerSide ?? selectedSide;
  const learnerViewpoint = session?.viewpoints.find(
    (viewpoint) => viewpoint.side === learnerSide
  );
  const sortedTurns = React.useMemo(
    () =>
      [...(session?.turns ?? [])].sort((a, b) => a.turnIndex - b.turnIndex),
    [session?.turns]
  );

  return (
    <Drawer
      isOpen={isOpen}
      onClose={isBusy ? () => {} : onClose}
      title="Debate this"
      description={descriptionPreview}
      icon={<Swords className="size-4" />}
      widthClassName="w-full sm:w-[480px] md:w-[560px] lg:w-[600px]"
    >
      <div className="flex flex-col gap-4 p-4">
        {readOnly && (
          <InlineFeedback tone="info" title="Read-only access">
            You can review this debate transcript here, but starting, arguing,
            summarizing, or exiting a debate needs editor access to this
            workspace.
          </InlineFeedback>
        )}

        {error && (
          <InlineFeedback
            tone="destructive"
            title="Debate error"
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
            data-testid="debate-loading-state"
          >
            <Skeleton
              label="Loading debate sessions"
              className="h-4 w-44 rounded-lg"
            />
            <Skeleton
              label=""
              aria-hidden="true"
              className="h-24 w-full rounded-xl"
            />
            <p className="text-xs text-foreground-muted">
              Loading debate sessions…
            </p>
          </div>
        ) : loadError ? (
          <InlineFeedback
            tone="destructive"
            title="Could not load debate"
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
            <Swords
              aria-hidden="true"
              className="size-6 text-foreground-muted"
            />
            <h3 className="text-sm font-semibold text-foreground">
              Practice arguing a position
            </h3>
            <p className="max-w-md text-xs text-foreground-muted">
              See two credible opposing viewpoints, pick a side, and defend it
              across turns while the AI steelmans the other side and asks you
              to rebut. This is argumentation practice, not a mastery claim —
              there is no winner or score.
            </p>
            {readOnly ? (
              <p className="text-xs text-foreground-muted">
                You have view-only access. An editor or workspace owner can
                start a debate session.
              </p>
            ) : (
              <Button
                size="sm"
                onClick={() => void handleStart()}
                disabled={isStarting}
              >
                {isStarting ? "Starting…" : "Start debate"}
              </Button>
            )}
          </Surface>
        ) : (
          <div className="flex flex-col gap-4">
            <div className="flex flex-wrap items-center gap-2">
              <Badge
                variant={
                  session.status === "active"
                    ? "secondary"
                    : session.status === "summarized"
                      ? "success"
                      : "outline"
                }
              >
                {session.status === "active"
                  ? "In progress"
                  : session.status === "summarized"
                    ? "Summarized"
                    : "Exited"}
              </Badge>
              {session.learnerSide && (
                <Badge variant="info">
                  Arguing Side {session.learnerSide.toUpperCase()}
                </Badge>
              )}
              <span className="text-2xs text-foreground-muted">
                {session.turns.length} turns
              </span>
            </div>

            <p className="text-xs text-foreground-muted line-clamp-3">
              {truncate(session.topic, 300)}
            </p>

            <section
              aria-label="Opposing viewpoints"
              className="flex flex-col gap-2"
            >
              <h3 className="text-xs font-semibold text-foreground">
                Two opposing viewpoints
              </h3>
              <div className="grid gap-3">
                {session.viewpoints.map((viewpoint) => (
                  <ViewpointCard
                    key={viewpoint.side}
                    viewpoint={viewpoint}
                    isLearnerSide={session.learnerSide === viewpoint.side}
                  />
                ))}
              </div>
            </section>

            {session.status === "active" &&
              !session.learnerSide &&
              !readOnly && (
                <section
                  aria-label="Choose your side"
                  className="flex flex-col gap-2"
                >
                  <p className="text-xs font-medium text-foreground">
                    Choose the side you want to argue
                  </p>
                  <div
                    role="group"
                    aria-label="Choose your side"
                    className="flex flex-wrap gap-2"
                  >
                    {session.viewpoints.map((viewpoint) => (
                      <Button
                        key={viewpoint.side}
                        type="button"
                        size="sm"
                        variant={
                          selectedSide === viewpoint.side
                            ? "default"
                            : "outline"
                        }
                        aria-pressed={selectedSide === viewpoint.side}
                        onClick={() => {
                          setSelectedSide(viewpoint.side);
                          if (fieldError) setFieldError(null);
                        }}
                      >
                        Argue Side {viewpoint.side.toUpperCase()}
                      </Button>
                    ))}
                  </div>
                  {learnerViewpoint && (
                    <p className="text-2xs text-foreground-muted">
                      Selected: {learnerViewpoint.title}
                    </p>
                  )}
                </section>
              )}

            <p className="rounded-lg border border-border-subtle bg-background-secondary px-3 py-2 text-xs text-foreground-muted">
              {session.openingPrompt}
            </p>

            {sortedTurns.length > 0 && (
              <section
                aria-label="Debate transcript"
                aria-live="polite"
                className="flex flex-col gap-2 border-t border-border-subtle pt-3"
              >
                <h3 className="text-xs font-semibold text-foreground">
                  Transcript
                </h3>
                <ol className="flex flex-col gap-2">
                  {sortedTurns.map((turn) => (
                    <li
                      key={turn.id}
                      className="rounded-xl border border-border-subtle bg-background-secondary p-3"
                    >
                      <div className="flex items-center gap-2">
                        <Badge
                          variant={
                            turn.speaker === "learner"
                              ? "info"
                              : turn.speaker === "opponent"
                                ? "warning"
                                : "secondary"
                          }
                        >
                          {SPEAKER_LABEL[turn.speaker] ?? turn.speaker}
                        </Badge>
                      </div>
                      <p className="mt-2 whitespace-pre-wrap text-xs text-foreground">
                        {turn.content}
                      </p>
                    </li>
                  ))}
                </ol>
              </section>
            )}

            {session.status === "active" && !readOnly && (
              <form onSubmit={handleSubmit} className="flex flex-col gap-2">
                <label
                  htmlFor={textareaId}
                  className="text-xs font-medium text-foreground"
                >
                  {session.learnerSide
                    ? `Your ${session.turns.length > 0 ? "rebuttal" : "argument"} (Side ${session.learnerSide.toUpperCase()})`
                    : "Your argument"}
                </label>
                <Textarea
                  id={textareaId}
                  value={argument}
                  onChange={(event) => {
                    setArgument(event.target.value);
                    if (fieldError) setFieldError(null);
                  }}
                  placeholder="Argue for your chosen side with reasons or evidence…"
                  className="min-h-28"
                  maxLength={8000}
                  disabled={isSubmitting || isSummarizing || isExiting}
                  invalid={Boolean(fieldError)}
                  errorMessage={fieldError ?? undefined}
                />
                <div className="flex flex-wrap items-center justify-between gap-2">
                  <span className="text-2xs text-foreground-muted">
                    {argument.length} / 8000 characters
                  </span>
                  <Button
                    type="submit"
                    size="sm"
                    disabled={isSubmitting || isSummarizing || isExiting}
                  >
                    {isSubmitting ? (
                      <>
                        <Swords className="mr-1.5 size-3.5" />
                        Waiting for opposing side…
                      </>
                    ) : (
                      <>
                        <Send className="mr-1.5 size-3.5" />
                        {session.learnerSide ? "Send rebuttal" : "Submit argument"}
                      </>
                    )}
                  </Button>
                </div>
                {isSubmitting && (
                  <p
                    role="status"
                    aria-live="polite"
                    className="text-xs text-foreground-muted"
                  >
                    Steelmanning the opposing side…
                  </p>
                )}
              </form>
            )}

            {session.status === "active" && readOnly && (
              <p className="text-xs text-foreground-muted">
                An editor or workspace owner must submit arguments and manage
                this debate.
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
                    Finish this debate
                  </p>
                  <p className="text-2xs text-foreground-muted">
                    Summarizing records an honest summary of both sides and one
                    unresolved question. It does not declare a winner or claim
                    topic or concept mastery. Exiting preserves the transcript.
                  </p>
                  <div className="flex flex-wrap items-center gap-2">
                    <Button
                      variant="default"
                      size="sm"
                      onClick={() => void handleSummarize()}
                      disabled={isBusy}
                    >
                      {isSummarizing
                        ? "Summarizing…"
                        : "Summarize debate"}
                    </Button>
                    <Button
                      variant="outline"
                      size="sm"
                      onClick={() => void handleExit()}
                      disabled={isBusy}
                    >
                      {isExiting ? "Exiting…" : "Exit debate"}
                    </Button>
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
                    {session.status === "summarized"
                      ? "Debate summarized"
                      : "Debate exited"}
                  </p>
                </div>
                <p className="text-xs text-foreground-muted">
                  The transcript is preserved. Argumentation practice does not
                  mark any topic or concept as mastered.
                </p>
                {session.summary && (
                  <div>
                    <h3 className="text-xs font-semibold text-foreground">
                      Summary
                    </h3>
                    <p className="mt-1 whitespace-pre-wrap text-xs text-foreground-muted">
                      {session.summary}
                    </p>
                  </div>
                )}
                {!readOnly && (
                  <div>
                    <Button
                      size="sm"
                      variant="outline"
                      onClick={() => void handleStart()}
                      disabled={isStarting}
                    >
                      {isStarting ? "Starting…" : "Start a new debate"}
                    </Button>
                  </div>
                )}
              </Surface>
            )}
          </div>
        )}
      </div>
    </Drawer>
  );
}
