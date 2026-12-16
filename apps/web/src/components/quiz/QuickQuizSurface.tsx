"use client";

import React, { useCallback, useEffect, useMemo, useRef, useState } from "react";
import {
  ArrowLeft,
  ArrowRight,
  Brain,
  CheckCircle2,
  Loader2,
  RefreshCw,
  Sparkles,
  XCircle,
} from "lucide-react";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Drawer } from "@/components/ui/drawer";
import { EmptyState, InlineFeedback } from "@/components/ui/feedback";
import { Input } from "@/components/ui/input";
import { Skeleton } from "@/components/ui/skeleton";
import { Surface } from "@/components/ui/surface";
import { Textarea } from "@/components/ui/textarea";
import {
  generateQuickQuiz,
  getQuickQuiz,
  quizFormatLabel,
  submitQuickQuiz,
  type QuizGenerationConfig,
  type QuizQuestion,
  type QuizSession,
} from "@/lib/quizApi";
import { safeGetItem, safeRemoveItem, safeSetItem } from "@/lib/storage";

export interface QuickQuizSurfaceProps {
  workspaceId: string;
  nodeId: string;
  nodePreview?: string;
  count?: number;
  generationConfig?: QuizGenerationConfig;
  /** When provided, the surface renders inside the shared Drawer primitive. */
  isOpen?: boolean;
  onClose?: () => void;
  onCompleted?: (session: QuizSession) => void;
  autoStart?: boolean;
}

type Phase = "loading" | "ready" | "submitting" | "results" | "error";

function errorMessage(error: unknown, fallback: string): string {
  if (error instanceof Error && error.message) return error.message;
  if (typeof error === "object" && error !== null) {
    const detail = (error as { detail?: unknown }).detail;
    if (typeof detail === "string" && detail.trim()) return detail;
  }
  return fallback;
}

function storageKey(workspaceId: string, nodeId: string): string {
  return `graphmind_quick_quiz_${workspaceId}_${nodeId}`;
}

function trueFalseOptions(question: QuizQuestion) {
  if (question.options && question.options.length > 0) return question.options;
  return [
    { id: "true", text: "True" },
    { id: "false", text: "False" },
  ];
}

export function QuickQuizSurface({
  workspaceId,
  nodeId,
  nodePreview = "",
  count = 4,
  generationConfig,
  isOpen,
  onClose,
  onCompleted,
  autoStart = true,
}: QuickQuizSurfaceProps) {
  const active = isOpen === undefined ? true : isOpen;
  const provider = generationConfig?.provider;
  const model = generationConfig?.model;
  const apiKey = generationConfig?.apiKey;
  const baseUrl = generationConfig?.baseUrl;

  const [phase, setPhase] = useState<Phase>(autoStart ? "loading" : "ready");
  const [session, setSession] = useState<QuizSession | null>(null);
  const [currentIndex, setCurrentIndex] = useState(0);
  const [answers, setAnswers] = useState<Record<string, string>>({});
  const [error, setError] = useState<string | null>(null);
  const [submitError, setSubmitError] = useState<string | null>(null);
  const [isSubmitting, setIsSubmitting] = useState(false);
  const requestRef = useRef(0);
  const questionRef = useRef<HTMLDivElement>(null);
  const startedRef = useRef<string | null>(null);

  const config = useMemo<QuizGenerationConfig>(
    () => ({ provider, model, apiKey, baseUrl }),
    [provider, model, apiKey, baseUrl]
  );

  const generate = useCallback(async () => {
    const requestId = ++requestRef.current;
    setPhase("loading");
    setError(null);
    setSubmitError(null);
    setSession(null);
    setAnswers({});
    setCurrentIndex(0);
    safeRemoveItem(storageKey(workspaceId, nodeId));
    try {
      const created = await generateQuickQuiz(workspaceId, {
        nodeId,
        count,
        ...config,
      });
      if (requestId !== requestRef.current) return;
      safeSetItem(storageKey(workspaceId, nodeId), created.id);
      setSession(created);
      if (created.questions.length === 0) {
        setPhase("ready");
        return;
      }
      setPhase(created.status === "completed" ? "results" : "ready");
    } catch (err) {
      if (requestId !== requestRef.current) return;
      setError(errorMessage(err, "Could not generate a quiz for this response."));
      setPhase("error");
    }
  }, [workspaceId, nodeId, count, config]);

  const loadOrGenerate = useCallback(async () => {
    const requestId = ++requestRef.current;
    setPhase("loading");
    setError(null);
    setSubmitError(null);
    setSession(null);
    setAnswers({});
    setCurrentIndex(0);
    const key = storageKey(workspaceId, nodeId);
    const storedId = safeGetItem(key);
    if (storedId) {
      try {
        const existing = await getQuickQuiz(workspaceId, storedId);
        if (requestId !== requestRef.current) return;
        if (existing && existing.nodeId === nodeId) {
          setSession(existing);
          setPhase(existing.status === "completed" ? "results" : "ready");
          return;
        }
      } catch {
        if (requestId !== requestRef.current) return;
        safeRemoveItem(key);
      }
    }
    if (requestId !== requestRef.current) return;
    await generate();
  }, [workspaceId, nodeId, generate]);

  useEffect(() => {
    if (!active || !autoStart || !workspaceId || !nodeId) return;
    const scopeKey = `${workspaceId}:${nodeId}:${session?.id ?? "new"}`;
    if (startedRef.current === scopeKey && session) return;
    startedRef.current = scopeKey;
    void loadOrGenerate();
    // Re-run only when the quiz target or active state changes, not on every render.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [active, autoStart, workspaceId, nodeId]);

  useEffect(() => {
    if (phase === "ready" && !session?.results && questionRef.current) {
      const target = questionRef.current.querySelector<HTMLElement>(
        "button:not([disabled]), input:not([disabled]), textarea:not([disabled])"
      );
      target?.focus();
    }
  }, [phase, currentIndex, session?.id, session?.results]);

  const currentQuestion: QuizQuestion | null = useMemo(() => {
    if (!session || session.questions.length === 0) return null;
    return session.questions[Math.min(currentIndex, session.questions.length - 1)] ?? null;
  }, [session, currentIndex]);

  const currentAnswer = currentQuestion ? answers[currentQuestion.id] ?? "" : "";
  const canAdvance = Boolean(currentAnswer.trim());
  const isLastQuestion = Boolean(
    session && currentIndex >= session.questions.length - 1
  );

  const setAnswer = (questionId: string, value: string) => {
    setAnswers((prev) => ({ ...prev, [questionId]: value }));
  };

  const handleSubmit = useCallback(async () => {
    if (!session || isSubmitting) return;
    setIsSubmitting(true);
    setPhase("submitting");
    setSubmitError(null);
    try {
      const payload = session.questions.map((question) => ({
        questionId: question.id,
        answer: (answers[question.id] ?? "").trim(),
      }));
      const updated = await submitQuickQuiz(workspaceId, session.id, {
        answers: payload,
        ...config,
      });
      setSession(updated);
      setPhase("results");
      if (typeof window !== "undefined") {
        window.dispatchEvent(
          new CustomEvent("concept-mastery-updated", {
            detail: {
              workspaceId,
              nodeId,
              quizId: updated.id,
              concept: updated.concept,
              score: updated.score,
            },
          })
        );
      }
      onCompleted?.(updated);
    } catch (err) {
      setSubmitError(
        errorMessage(err, "Could not submit your quiz answers. Your answers are still here.")
      );
      setPhase("ready");
    } finally {
      setIsSubmitting(false);
    }
  }, [session, isSubmitting, answers, workspaceId, nodeId, config, onCompleted]);

  const handleAdvance = () => {
    if (!currentQuestion || !canAdvance) return;
    if (!isLastQuestion) {
      setCurrentIndex((index) => index + 1);
      return;
    }
    void handleSubmit();
  };

  const handleNewQuiz = () => {
    startedRef.current = null;
    void generate();
  };

  const results = session?.results ?? [];
  const scorePercent = session ? Math.round(session.score * 100) : 0;

  const optionTextFor = (questionId: string, optionId: string): string | null => {
    const question = session?.questions.find((item) => item.id === questionId);
    const option = question?.options.find((item) => item.id === optionId);
    return option?.text ?? null;
  };

  const displayAnswer = (
    questionId: string,
    format: QuizQuestion["format"],
    answer: string
  ): string => {
    if (format === "multiple_choice") {
      return optionTextFor(questionId, answer) ?? answer;
    }
    if (format === "true_false") {
      const normalized = answer.trim().toLowerCase();
      if (normalized === "true") return "True";
      if (normalized === "false") return "False";
    }
    return answer;
  };

  const content = (
    <div className="flex min-h-0 flex-1 flex-col">
      {phase === "loading" && (
        <div
          role="status"
          aria-live="polite"
          className="space-y-3 p-4 sm:p-5"
          data-testid="quick-quiz-loading"
        >
          <div className="flex items-center gap-2 text-sm font-medium text-foreground">
            <Brain aria-hidden="true" className="size-4" />
            <span>Generating a quiz from this response…</span>
          </div>
          <Skeleton label="Generating quiz questions" className="h-5 w-2/3" />
          <Skeleton label="" aria-hidden="true" className="h-16 w-full" />
          <Skeleton label="" aria-hidden="true" className="h-10 w-full" />
          <Skeleton label="" aria-hidden="true" className="h-10 w-full" />
        </div>
      )}

      {phase === "error" && (
        <div className="space-y-3 p-4 sm:p-5">
          <InlineFeedback
            tone="destructive"
            title="Could not generate quiz"
            action={
              <Button variant="outline" size="sm" onClick={() => void loadOrGenerate()}>
                <RefreshCw aria-hidden="true" className="size-3" />
                Retry
              </Button>
            }
          >
            {error ?? "Please try again."}
          </InlineFeedback>
        </div>
      )}

      {phase === "ready" && session && session.questions.length === 0 && (
        <div className="p-4 sm:p-5">
          <EmptyState
            icon={<Brain aria-hidden="true" className="size-5" />}
            title="No quiz questions available"
            description="The selected response did not return any questions. Try generating again."
            action={
              <Button variant="outline" size="sm" onClick={handleNewQuiz}>
                <RefreshCw aria-hidden="true" className="size-3" />
                Try again
              </Button>
            }
          />
        </div>
      )}

      {(phase === "ready" || phase === "submitting") && session && currentQuestion && (
        <div className="flex min-h-0 flex-1 flex-col">
          <div className="space-y-3 border-b border-border-subtle p-4 sm:p-5">
            <div className="flex flex-wrap items-center justify-between gap-2">
              <div className="flex items-center gap-2">
                <Badge variant="secondary" className="gap-1.5 py-0.5">
                  <Sparkles aria-hidden="true" className="size-3 text-foreground" />
                  Quick Quiz
                </Badge>
                {session.concept && (
                  <Badge variant="outline" className="max-w-[240px] truncate text-2xs">
                    {session.concept}
                  </Badge>
                )}
              </div>
              <span className="text-2xs font-medium text-foreground-muted" aria-live="polite">
                Question {currentIndex + 1} of {session.questions.length}
              </span>
            </div>
            <div
              role="progressbar"
              aria-label="Quiz progress"
              aria-valuemin={0}
              aria-valuemax={session.questions.length}
              aria-valuenow={currentIndex + 1}
              className="h-1.5 w-full overflow-hidden rounded-full bg-background-secondary"
            >
              <div
                className="h-full rounded-full bg-foreground transition-all duration-200 motion-reduce:transition-none"
                style={{
                  width: `${((currentIndex + 1) / session.questions.length) * 100}%`,
                }}
              />
            </div>
          </div>

          <div
            ref={questionRef}
            className="min-h-0 flex-1 space-y-4 overflow-y-auto p-4 sm:p-5"
            data-testid="quick-quiz-question"
          >
            <div className="space-y-1.5">
              <Badge variant="mono" className="text-2xs">
                {quizFormatLabel(currentQuestion.format)}
              </Badge>
              <h3 className="whitespace-pre-wrap text-sm font-semibold leading-relaxed text-foreground">
                {currentQuestion.question}
              </h3>
            </div>

            {currentQuestion.format === "multiple_choice" ||
            currentQuestion.format === "true_false" ? (
              <div
                role="group"
                aria-label={
                  currentQuestion.format === "true_false"
                    ? "True or false options"
                    : "Answer options"
                }
                className="space-y-2"
              >
                {(currentQuestion.format === "true_false"
                  ? trueFalseOptions(currentQuestion)
                  : currentQuestion.options
                ).map((option, index) => {
                  const selected = currentAnswer === option.id;
                  return (
                    <Button
                      key={option.id}
                      type="button"
                      variant="outline"
                      aria-pressed={selected}
                      disabled={isSubmitting}
                      onClick={() => setAnswer(currentQuestion.id, option.id)}
                      className={`h-auto w-full items-start justify-start whitespace-normal rounded-xl border p-3 text-left text-xs font-normal shadow-none ${
                        selected
                          ? "border-foreground bg-surface-hover text-foreground ring-1 ring-foreground/30"
                          : "border-border bg-surface text-foreground hover:border-border-strong hover:bg-surface-hover"
                      }`}
                    >
                      <span
                        aria-hidden="true"
                        className="mr-3 mt-0.5 flex size-5 shrink-0 items-center justify-center rounded-md bg-surface-hover text-2xs font-bold text-foreground-muted"
                      >
                        {currentQuestion.format === "true_false"
                          ? option.text.charAt(0)
                          : option.id || String.fromCharCode(65 + index)}
                      </span>
                      <span className="flex-1 leading-relaxed">{option.text}</span>
                    </Button>
                  );
                })}
              </div>
            ) : currentQuestion.format === "fill_in_blank" ? (
              <form
                className="space-y-2"
                onSubmit={(event) => {
                  event.preventDefault();
                  handleAdvance();
                }}
              >
                <label
                  htmlFor={`quick-quiz-answer-${currentQuestion.id}`}
                  className="block text-xs font-medium text-foreground-muted"
                >
                  Your answer
                </label>
                <Input
                  id={`quick-quiz-answer-${currentQuestion.id}`}
                  value={currentAnswer}
                  onChange={(event) => setAnswer(currentQuestion.id, event.target.value)}
                  placeholder="Type the missing term…"
                  aria-label="Your answer"
                  disabled={isSubmitting}
                />
              </form>
            ) : (
              <form
                className="space-y-2"
                onSubmit={(event) => {
                  event.preventDefault();
                  handleAdvance();
                }}
              >
                <label
                  htmlFor={`quick-quiz-answer-${currentQuestion.id}`}
                  className="block text-xs font-medium text-foreground-muted"
                >
                  Your explanation
                </label>
                <Textarea
                  id={`quick-quiz-answer-${currentQuestion.id}`}
                  value={currentAnswer}
                  onChange={(event) => setAnswer(currentQuestion.id, event.target.value)}
                  onKeyDown={(event) => {
                    if ((event.metaKey || event.ctrlKey) && event.key === "Enter") {
                      event.preventDefault();
                      handleAdvance();
                    }
                  }}
                  placeholder="Explain in your own words…"
                  aria-label="Your explanation"
                  disabled={isSubmitting}
                  className="text-sm"
                />
                <p className="text-2xs text-foreground-muted">
                  Tip: press {typeof navigator !== "undefined" && /Mac/i.test(navigator.platform) ? "⌘" : "Ctrl"}+Enter to continue.
                </p>
              </form>
            )}

            {submitError && (
              <InlineFeedback
                tone="destructive"
                title="Could not submit quiz"
                action={
                  <Button
                    variant="outline"
                    size="sm"
                    onClick={() => void handleSubmit()}
                    loading={isSubmitting}
                  >
                    Retry submit
                  </Button>
                }
              >
                {submitError}
              </InlineFeedback>
            )}
          </div>

          {isSubmitting && (
            <div
              role="status"
              aria-live="polite"
              className="flex items-center gap-2 border-t border-border-subtle bg-background-secondary px-4 py-2 text-2xs font-medium text-foreground-muted sm:px-5"
              data-testid="quick-quiz-submitting"
            >
              <Loader2
                aria-hidden="true"
                className="size-3 animate-spin motion-reduce:animate-none"
              />
              Grading your answers…
            </div>
          )}

          <div className="flex items-center justify-between gap-2 border-t border-border bg-surface p-4 sm:p-5">
            <Button
              type="button"
              variant="ghost"
              size="sm"
              disabled={currentIndex === 0 || isSubmitting}
              onClick={() => setCurrentIndex((index) => Math.max(0, index - 1))}
            >
              <ArrowLeft aria-hidden="true" className="size-3" />
              Previous
            </Button>
            <Button
              type="button"
              size="sm"
              disabled={!canAdvance || isSubmitting}
              loading={isSubmitting}
              onClick={handleAdvance}
            >
              {isLastQuestion ? "Submit quiz" : "Next question"}
              {!isLastQuestion && <ArrowRight aria-hidden="true" className="size-3" />}
            </Button>
          </div>
        </div>
      )}

      {phase === "results" && session && (
        <div className="min-h-0 flex-1 space-y-4 overflow-y-auto p-4 sm:p-5">
          <Surface variant="muted" radius="widget" className="space-y-2 p-4">
            <div className="flex flex-wrap items-center justify-between gap-2">
              <div className="flex items-center gap-2">
                <Badge variant={scorePercent >= 80 ? "success" : "info"}>
                  {session.correctCount} of {session.totalQuestions} correct
                </Badge>
                {session.concept && (
                  <Badge variant="outline" className="max-w-[220px] truncate text-2xs">
                    {session.concept}
                  </Badge>
                )}
              </div>
              <span className="text-sm font-semibold text-foreground" role="status">
                Score: {scorePercent}%
              </span>
            </div>
            <p className="text-xs text-foreground-muted">
              Your concept mastery has been updated from this quiz attempt.
            </p>
            <div className="flex flex-wrap gap-2 pt-1">
              <Button variant="outline" size="sm" onClick={handleNewQuiz}>
                <RefreshCw aria-hidden="true" className="size-3" />
                New quiz
              </Button>
              {onClose && (
                <Button variant="ghost" size="sm" onClick={onClose}>
                  Done
                </Button>
              )}
            </div>
          </Surface>

          <div className="space-y-3">
            {results.map((result, index) => (
              <Surface
                key={result.questionId}
                variant="base"
                radius="widget"
                className="space-y-2 p-3.5"
              >
                <div className="flex items-start justify-between gap-2">
                  <h4 className="text-xs font-semibold leading-relaxed text-foreground">
                    {index + 1}. {result.question}
                  </h4>
                  <Badge variant={result.isCorrect ? "success" : "destructive"}>
                    {result.isCorrect ? (
                      <span className="inline-flex items-center gap-1">
                        <CheckCircle2 aria-hidden="true" className="size-3" />
                        Correct
                      </span>
                    ) : (
                      <span className="inline-flex items-center gap-1">
                        <XCircle aria-hidden="true" className="size-3" />
                        Incorrect
                      </span>
                    )}
                  </Badge>
                </div>
                <p className="text-xs text-foreground-muted">
                  <span className="font-medium text-foreground">Your answer:</span>{" "}
                  {result.userAnswer
                    ? displayAnswer(result.questionId, result.format, result.userAnswer)
                    : "(no answer)"}
                </p>
                {!result.isCorrect && (
                  <p className="text-xs text-foreground-muted">
                    <span className="font-medium text-foreground">Correct answer:</span>{" "}
                    {displayAnswer(result.questionId, result.format, result.correctAnswer)}
                  </p>
                )}
                {result.explanation && (
                  <p className="text-xs text-foreground-muted">{result.explanation}</p>
                )}
                {result.feedback && (
                  <p className="text-xs text-foreground-muted">
                    <span className="font-medium text-foreground">Feedback:</span>{" "}
                    {result.feedback}
                  </p>
                )}
              </Surface>
            ))}
          </div>
        </div>
      )}
    </div>
  );

  if (isOpen !== undefined) {
    return (
      <Drawer
        isOpen={isOpen}
        onClose={onClose ?? (() => undefined)}
        title="Quick quiz"
        description={session?.concept || "Retrieval check for this response"}
        icon={<Brain aria-hidden="true" className="size-4" />}
      >
        {content}
      </Drawer>
    );
  }

  return (
    <Surface variant="base" radius="card" className="overflow-hidden">
      <div className="flex items-center gap-2 border-b border-border-subtle p-4">
        <div className="flex size-7 shrink-0 items-center justify-center rounded-lg border border-border bg-muted text-foreground shadow-xs">
          <Brain aria-hidden="true" className="size-3.5" />
        </div>
        <div className="min-w-0">
          <p className="text-xs font-semibold text-foreground">Quick quiz</p>
          <p className="truncate text-2xs text-foreground-muted">
            {session?.concept || "Retrieval check for this response"}
          </p>
        </div>
      </div>
      {content}
    </Surface>
  );
}
