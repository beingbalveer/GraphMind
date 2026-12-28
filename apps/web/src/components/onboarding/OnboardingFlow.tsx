"use client";

import React, { useCallback, useEffect, useId, useMemo, useRef, useState } from "react";
import { useRouter } from "next/navigation";
import { Clock, Sparkles } from "lucide-react";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { InlineFeedback } from "@/components/ui/feedback";
import { LogoBadge } from "@/components/ui/Logo";
import { SegmentedTabs } from "@/components/ui/segmented-tabs";
import { Surface } from "@/components/ui/surface";
import { Textarea } from "@/components/ui/textarea";
import { JobGenerationPanel } from "@/components/roadmap/JobGenerationPanel";
import { useRoadmapJob } from "@/hooks/useRoadmapJob";
import {
  getOnboardingState,
  listCareerTemplates,
  skipOnboarding,
  submitOnboarding,
  type CareerTemplate,
  type OnboardingState,
} from "@/lib/onboardingApi";
import {
  ONBOARDING_GOAL_MAX_LENGTH,
  ONBOARDING_LEVEL_OPTIONS,
  ONBOARDING_MINUTES_OPTIONS,
  buildOnboardingSubmission,
  createOnboardingAnswers,
  onboardingFingerprint,
  templateGoalSuggestion,
  validateOnboardingAnswers,
  type OnboardingAnswers,
  type OnboardingErrors,
} from "@/lib/onboarding";
import { completedRoadmapTarget } from "@/lib/studioGeneration";
import type { JobSnapshot } from "@/lib/roadmapTypes";
import {
  buildCareerTemplatesUrl,
  buildDashboardUrl,
  buildWorkspaceUrl,
} from "@/lib/urls";
import { cn } from "@/lib/utils";

type QuestionStep = "goal" | "level" | "time";
type Step = QuestionStep | "review";
const QUESTION_STEPS: QuestionStep[] = ["goal", "level", "time"];

export interface OnboardingFlowProps {
  /** Override completion navigation (tests / embedding); defaults to canonical URL. */
  onCompleted?: (workspaceId: string, job: JobSnapshot) => void;
  className?: string;
}

/**
 * OnboardingFlow (Phase 7 §7.1) — accessible 3-question goal-setting flow.
 *
 * Answers are submitted through the real onboarding API which creates and
 * starts a durable roadmap generation job. The page follows that job through
 * `useRoadmapJob` and never fabricates content: a missing provider surfaces
 * the server's recoverable error with retry and settings guidance.
 */
export function OnboardingFlow({ onCompleted, className }: OnboardingFlowProps) {
  const router = useRouter();
  const fieldId = useId();
  const [state, setState] = useState<OnboardingState | null>(null);
  const [templates, setTemplates] = useState<CareerTemplate[]>([]);
  const [loading, setLoading] = useState(true);
  const [loadError, setLoadError] = useState<string | null>(null);
  const [reloadTick, setReloadTick] = useState(0);
  const [answers, setAnswers] = useState<OnboardingAnswers>(() =>
    createOnboardingAnswers(),
  );
  const [step, setStep] = useState<Step>("goal");
  const [errors, setErrors] = useState<OnboardingErrors>({});
  const [submitting, setSubmitting] = useState(false);
  const [submitError, setSubmitError] = useState<string | null>(null);
  const [skipping, setSkipping] = useState(false);
  const [skipError, setSkipError] = useState<string | null>(null);
  const [watchingId, setWatchingId] = useState<string | null>(null);
  const [resumed, setResumed] = useState(false);
  const [ignoredSkip, setIgnoredSkip] = useState(false);
  const stepHeading = useRef<HTMLHeadingElement>(null);
  const previousStep = useRef<Step>("goal");
  const openedResult = useRef<string | null>(null);
  const submissionRef = useRef<{
    fingerprint: string;
    key: string;
  } | null>(null);

  const { job, events, connection, error, cancel, retry, answer } =
    useRoadmapJob(watchingId);
  const target = completedRoadmapTarget(job);

  useEffect(() => {
    let disposed = false;
    const controller = new AbortController();
    setLoading(true);
    setLoadError(null);
    Promise.allSettled([
      getOnboardingState(controller.signal),
      listCareerTemplates(controller.signal),
    ]).then(([stateResult, templateResult]) => {
      if (disposed) return;
      if (templateResult.status === "fulfilled") {
        setTemplates(templateResult.value);
      }
      if (stateResult.status === "rejected") {
        setLoadError(
          stateResult.reason instanceof Error
            ? stateResult.reason.message
            : "Could not load your onboarding status.",
        );
        setLoading(false);
        return;
      }
      const next = stateResult.value;
      setState(next);
      setAnswers(
        createOnboardingAnswers({
          goal: next.goal ?? "",
          level: next.level ?? "beginner",
          minutesPerDay: next.minutesPerDay ?? 30,
          careerTemplateId: next.careerTemplateId,
        }),
      );
      if (next.roadmapJobId && next.status !== "completed" && next.status !== "skipped") {
        setResumed(true);
        setWatchingId(next.roadmapJobId);
      }
      setLoading(false);
    });
    return () => {
      disposed = true;
      controller.abort();
    };
  }, [reloadTick]);

  useEffect(() => {
    if (previousStep.current !== step) {
      previousStep.current = step;
      stepHeading.current?.focus();
    }
  }, [step]);

  const openWorkspace = useCallback(() => {
    if (!target) return;
    if (onCompleted) onCompleted(target.workspaceId, job as JobSnapshot);
    else router.replace(buildWorkspaceUrl(target.workspaceId));
  }, [target, onCompleted, router, job]);

  useEffect(() => {
    if (!job || !target || !watchingId || job.id !== watchingId) return;
    if (openedResult.current === job.id) return;
    openedResult.current = job.id;
    openWorkspace();
  }, [job, target, watchingId, openWorkspace]);

  const selectedTemplate = useMemo(
    () => templates.find((template) => template.id === answers.careerTemplateId) ?? null,
    [templates, answers.careerTemplateId],
  );

  const selectTemplate = (template: CareerTemplate | null) => {
    setAnswers((previous) => {
      const previousTemplate = templates.find(
        (item) => item.id === previous.careerTemplateId,
      );
      const previousSuggestion = previousTemplate
        ? templateGoalSuggestion(previousTemplate)
        : "";
      const goal =
        template && (!previous.goal.trim() || previous.goal === previousSuggestion)
          ? templateGoalSuggestion(template)
          : previous.goal;
      return {
        ...previous,
        careerTemplateId: template?.id ?? null,
        goal,
      };
    });
    setErrors((previous) => ({ ...previous, goal: undefined }));
  };

  const updateAnswer = <K extends keyof OnboardingAnswers>(
    field: K,
    value: OnboardingAnswers[K],
  ) => {
    setAnswers((previous) => ({ ...previous, [field]: value }));
    setErrors((previous) => ({ ...previous, [field]: undefined }));
  };

  const validateStep = (current: Step): boolean => {
    if (current === "review") {
      const validation = validateOnboardingAnswers(answers);
      setErrors(validation.errors);
      return validation.valid;
    }
    if (current === "goal") {
      const validation = validateOnboardingAnswers(answers);
      const goal = validation.errors.goal;
      setErrors((previous) => ({ ...previous, goal }));
      return !goal;
    }
    return true;
  };

  const next = () => {
    if (!validateStep(step)) return;
    if (step === "goal") setStep("level");
    else if (step === "level") setStep("time");
    else if (step === "time") setStep("review");
  };

  const back = () => {
    setSubmitError(null);
    if (step === "review") setStep("time");
    else if (step === "time") setStep("level");
    else if (step === "level") setStep("goal");
  };

  const submit = async () => {
    if (submitting) return;
    const validation = validateOnboardingAnswers(answers);
    if (!validation.valid) {
      setErrors(validation.errors);
      setStep(validation.errors.goal ? "goal" : validation.errors.level ? "level" : "time");
      return;
    }
    setSubmitting(true);
    setSubmitError(null);
    try {
      const fingerprint = onboardingFingerprint(answers);
      if (!submissionRef.current || submissionRef.current.fingerprint !== fingerprint) {
        submissionRef.current = { fingerprint, key: crypto.randomUUID() };
      }
      const nextState = await submitOnboarding(
        buildOnboardingSubmission(answers),
        submissionRef.current.key,
      );
      setState(nextState);
      if (nextState.roadmapJobId && nextState.status !== "completed") {
        openedResult.current = null;
        setResumed(false);
        setIgnoredSkip(false);
        setWatchingId(nextState.roadmapJobId);
      } else if (nextState.status === "completed" && nextState.roadmapJobId) {
        setState(nextState);
      } else {
        setSubmitError("The server did not return a roadmap generation job. Try again.");
      }
    } catch (failure) {
      setSubmitError(
        failure instanceof Error
          ? failure.message
          : "Could not start generation. Your answers are still here.",
      );
    } finally {
      setSubmitting(false);
    }
  };

  const handleSkip = async () => {
    if (skipping) return;
    setSkipping(true);
    setSkipError(null);
    try {
      await skipOnboarding();
      router.push(buildDashboardUrl());
    } catch (failure) {
      setSkipError(
        failure instanceof Error
          ? failure.message
          : "Could not skip onboarding right now.",
      );
    } finally {
      setSkipping(false);
    }
  };

  const editAnswers = () => {
    openedResult.current = null;
    submissionRef.current = null;
    setResumed(false);
    setSubmitError(null);
    setWatchingId(null);
    setStep("review");
  };

  const questionIndex = QUESTION_STEPS.indexOf(step as QuestionStep);
  const stepTitle =
    step === "goal"
      ? "What do you want to learn?"
      : step === "level"
        ? "What is your current level?"
        : step === "time"
          ? "How much time can you study each day?"
          : "Review your answers";

  const showSkipped =
    state?.status === "skipped" && !watchingId && !ignoredSkip;
  const showCompleted =
    state?.status === "completed" && !watchingId && Boolean(state.workspaceId);
  const selectedLevelLabel =
    ONBOARDING_LEVEL_OPTIONS.find((option) => option.value === answers.level)?.label ??
    answers.level;
  const selectedMinutesOption = ONBOARDING_MINUTES_OPTIONS.find(
    (option) => option.value === answers.minutesPerDay,
  );

  return (
    <div className={cn("min-h-screen bg-background text-foreground", className)}>
      <header className="flex h-13 shrink-0 items-center justify-between border-b border-border-subtle bg-background px-4 sm:px-6">
        <div className="flex items-center gap-2.5">
          <LogoBadge size="sm" />
          <span className="font-display text-lg text-foreground">GraphMind</span>
        </div>
        <span className="text-xs text-foreground-muted">First-run setup</span>
      </header>
      <main className="mx-auto w-full max-w-3xl px-4 py-8 sm:px-8 sm:py-10">
        <section
          aria-labelledby={`${fieldId}-title`}
          className="space-y-6"
          data-testid="onboarding-flow"
        >
          <div>
            <Badge variant="secondary">Onboarding</Badge>
            <h1
              id={`${fieldId}-title`}
              className="mt-4 text-xl font-semibold text-foreground"
            >
              {watchingId ? "Building your first roadmap" : "Set your learning goal"}
            </h1>
            <p className="mt-2 text-sm leading-6 text-foreground-muted">
              Answer three quick questions and GraphMind launches the real
              roadmap generation pipeline for your first learning workspace.
            </p>
          </div>

          {loading && (
            <Surface variant="base" radius="card" className="p-5">
              <p role="status" className="text-sm text-foreground-muted">
                Loading your onboarding status…
              </p>
            </Surface>
          )}

          {loadError && !loading && (
            <InlineFeedback
              tone="destructive"
              title="Could not load onboarding"
              action={
                <Button
                  size="sm"
                  variant="outline"
                  onClick={() => setReloadTick((tick) => tick + 1)}
                >
                  Retry
                </Button>
              }
            >
              {loadError}
            </InlineFeedback>
          )}

          {!loading && !loadError && watchingId && (
            <>
              {resumed && (
                <p role="status" className="text-xs text-foreground-muted">
                  Resumed your in-progress generation. It stays saved on the
                  server.
                </p>
              )}
              <JobGenerationPanel
                job={job}
                events={events}
                connection={connection}
                error={error}
                onCancel={cancel}
                onRetry={retry}
                onAnswer={answer}
                onBackground={() => router.push(buildDashboardUrl())}
                onOpenWorkspace={target ? openWorkspace : undefined}
                onEditRequest={
                  job && ["failed", "canceled"].includes(job.status)
                    ? editAnswers
                    : undefined
                }
                editLabel="Edit answers"
                workspaceId={state?.workspaceId ?? null}
              />
            </>
          )}

          {!loading && !loadError && !watchingId && showCompleted && state && (
            <Surface variant="base" radius="card" className="space-y-4 p-5">
              <h2 className="text-lg font-semibold text-foreground">
                Your roadmap is ready
              </h2>
              <p className="text-sm text-foreground-muted">
                Your first learning workspace has been created from your
                onboarding answers.
              </p>
              <div className="flex flex-wrap gap-2">
                <Button
                  onClick={() =>
                    state.workspaceId &&
                    router.push(buildWorkspaceUrl(state.workspaceId))
                  }
                >
                  Open your roadmap
                </Button>
                <Button
                  variant="outline"
                  onClick={() => router.push(buildCareerTemplatesUrl())}
                >
                  Browse career templates
                </Button>
              </div>
            </Surface>
          )}

          {!loading && !loadError && !watchingId && showSkipped && (
            <Surface variant="base" radius="card" className="space-y-4 p-5">
              <h2 className="text-lg font-semibold text-foreground">
                Onboarding skipped
              </h2>
              <p className="text-sm text-foreground-muted">
                You can keep exploring on your own. Set a goal whenever you want
                a generated roadmap.
              </p>
              <div className="flex flex-wrap gap-2">
                <Button onClick={() => setIgnoredSkip(true)}>
                  Set a learning goal
                </Button>
                <Button
                  variant="outline"
                  onClick={() => router.push(buildCareerTemplatesUrl())}
                >
                  Browse career templates
                </Button>
                <Button
                  variant="ghost"
                  onClick={() => router.push(buildDashboardUrl())}
                >
                  Go to dashboard
                </Button>
              </div>
            </Surface>
          )}

          {!loading &&
            !loadError &&
            !watchingId &&
            !showCompleted &&
            !showSkipped &&
            state !== null && (
              <Surface variant="base" radius="card" className="space-y-5 p-5">
                <div className="space-y-1">
                  <p
                    className="text-xs font-medium text-foreground-muted"
                    aria-live="polite"
                  >
                    {step === "review"
                      ? "Review your answers"
                      : `Step ${questionIndex + 1} of 3`}
                  </p>
                  <h2
                    ref={stepHeading}
                    tabIndex={-1}
                    className="text-lg font-semibold text-foreground outline-none"
                  >
                    {stepTitle}
                  </h2>
                </div>

                {step === "goal" && (
                  <div className="space-y-5">
                    <div className="space-y-2">
                      <label
                        htmlFor={`${fieldId}-goal`}
                        className="block text-sm font-medium text-foreground"
                      >
                        Learning goal
                      </label>
                      <Textarea
                        id={`${fieldId}-goal`}
                        value={answers.goal}
                        maxLength={ONBOARDING_GOAL_MAX_LENGTH}
                        placeholder="e.g. I want to learn backend engineering with Python"
                        invalid={Boolean(errors.goal)}
                        errorMessage={errors.goal}
                        onChange={(event) =>
                          updateAnswer("goal", event.target.value)
                        }
                      />
                      <p className="text-xs text-foreground-muted">
                        At least 10 characters.{" "}
                        {answers.careerTemplateId
                          ? "Optional when a career template is selected."
                          : "Or pick a curated career template below."}
                      </p>
                    </div>

                    <fieldset className="space-y-2">
                      <legend className="text-sm font-medium text-foreground">
                        Start from a career template{" "}
                        <span className="font-normal text-foreground-muted">
                          · optional
                        </span>
                      </legend>
                      <p className="text-xs text-foreground-muted">
                        Pick a curated path to prefill your goal. You can edit it
                        before continuing.
                      </p>
                      {templates.length > 0 ? (
                        <ul className="grid gap-2 sm:grid-cols-2">
                          {templates.map((template) => {
                            const selected =
                              answers.careerTemplateId === template.id;
                            return (
                              <li key={template.id}>
                                <Button
                                  type="button"
                                  variant={selected ? "secondary" : "outline"}
                                  aria-pressed={selected}
                                  className="h-auto w-full justify-start whitespace-normal p-3 text-left"
                                  onClick={() =>
                                    selectTemplate(selected ? null : template)
                                  }
                                >
                                  <span className="min-w-0">
                                    <span className="block text-sm font-medium text-foreground">
                                      {template.title}
                                    </span>
                                    <span className="mt-0.5 block text-xs text-foreground-muted">
                                      {template.summary}
                                    </span>
                                  </span>
                                </Button>
                              </li>
                            );
                          })}
                        </ul>
                      ) : (
                        <p className="text-xs text-foreground-muted">
                          Career templates are unavailable right now; you can
                          still describe your goal.
                        </p>
                      )}
                    </fieldset>
                  </div>
                )}

                {step === "level" && (
                  <div className="space-y-3">
                    <fieldset className="space-y-2">
                      <legend className="sr-only">Current level</legend>
                      <SegmentedTabs
                        ariaLabel="Current level"
                        value={answers.level}
                        onChange={(value) =>
                          updateAnswer(
                            "level",
                            value as OnboardingAnswers["level"],
                          )
                        }
                        items={ONBOARDING_LEVEL_OPTIONS.map((option) => ({
                          id: option.value,
                          label: option.label,
                        }))}
                      />
                      <p className="text-xs text-foreground-muted">
                        Beginner starts with fundamentals, intermediate assumes
                        some familiarity, and advanced focuses on depth and
                        projects.
                      </p>
                      {errors.level && (
                        <p role="alert" className="text-xs text-destructive">
                          {errors.level}
                        </p>
                      )}
                    </fieldset>
                  </div>
                )}

                {step === "time" && (
                  <div className="space-y-3">
                    <fieldset className="space-y-2">
                      <legend className="sr-only">Time per day</legend>
                      <SegmentedTabs
                        ariaLabel="Time per day"
                        value={String(answers.minutesPerDay)}
                        onChange={(value) =>
                          updateAnswer(
                            "minutesPerDay",
                            Number(value) as OnboardingAnswers["minutesPerDay"],
                          )
                        }
                        items={ONBOARDING_MINUTES_OPTIONS.map((option) => ({
                          id: String(option.value),
                          label: option.label,
                        }))}
                      />
                      <p className="text-xs text-foreground-muted">
                        {selectedMinutesOption
                          ? `${selectedMinutesOption.description}. `
                          : ""}
                        Your exact minutes per day are saved with your
                        onboarding profile and pace the roadmap schedule.
                      </p>
                      {errors.minutesPerDay && (
                        <p role="alert" className="text-xs text-destructive">
                          {errors.minutesPerDay}
                        </p>
                      )}
                    </fieldset>
                  </div>
                )}

                {step === "review" && (
                  <div className="space-y-4">
                    <dl className="grid gap-3 text-sm sm:grid-cols-2">
                      <div className="min-w-0">
                        <dt className="text-xs text-foreground-muted">Goal</dt>
                        <dd className="mt-1 break-words text-foreground">
                          {answers.goal.trim() ||
                            (selectedTemplate
                              ? templateGoalSuggestion(selectedTemplate)
                              : "Not specified")}
                        </dd>
                      </div>
                      <div className="min-w-0">
                        <dt className="text-xs text-foreground-muted">
                          Career template
                        </dt>
                        <dd className="mt-1 break-words text-foreground">
                          {selectedTemplate?.title ?? "None"}
                        </dd>
                      </div>
                      <div className="min-w-0">
                        <dt className="text-xs text-foreground-muted">Level</dt>
                        <dd className="mt-1 text-foreground">
                          {selectedLevelLabel}
                        </dd>
                      </div>
                      <div className="min-w-0">
                        <dt className="text-xs text-foreground-muted">
                          Time per day
                        </dt>
                        <dd className="mt-1 text-foreground">
                          {answers.minutesPerDay} minutes
                          {selectedMinutesOption
                            ? ` · ${selectedMinutesOption.description}`
                            : ""}
                        </dd>
                      </div>
                    </dl>
                    {selectedTemplate && (
                      <div className="rounded-xl border border-border-subtle bg-background-secondary p-3 text-xs text-foreground-muted">
                        <span className="font-medium text-foreground">
                          {selectedTemplate.title}:
                        </span>{" "}
                        {selectedTemplate.summary}
                      </div>
                    )}

                    {submitError && (
                      <InlineFeedback
                        tone="destructive"
                        title="Could not start generation"
                        action={
                          <Button
                            size="sm"
                            variant="outline"
                            loading={submitting}
                            onClick={() => void submit()}
                          >
                            Retry
                          </Button>
                        }
                      >
                        {submitError}
                      </InlineFeedback>
                    )}
                  </div>
                )}

                {skipError && (
                  <InlineFeedback tone="destructive" title="Could not skip">
                    {skipError}
                  </InlineFeedback>
                )}

                <div className="flex flex-wrap items-center justify-between gap-2 border-t border-border-subtle pt-4">
                  <div className="flex items-center gap-2">
                    {step !== "goal" && (
                      <Button
                        type="button"
                        variant="outline"
                        onClick={back}
                        disabled={submitting || skipping}
                      >
                        Back
                      </Button>
                    )}
                    <Button
                      type="button"
                      variant="ghost"
                      onClick={() => void handleSkip()}
                      loading={skipping}
                      disabled={submitting}
                    >
                      Skip for now
                    </Button>
                  </div>
                  <div className="flex items-center gap-2">
                    {step === "review" ? (
                      <Button
                        type="button"
                        loading={submitting}
                        loadingLabel="Starting generation"
                        onClick={() => void submit()}
                      >
                        <Sparkles className="size-4" />
                        Create my roadmap
                      </Button>
                    ) : (
                      <Button type="button" onClick={next}>
                        Continue
                      </Button>
                    )}
                  </div>
                </div>
              </Surface>
            )}

          {!loading && !loadError && !watchingId && state === null && (
            <Surface variant="base" radius="card" className="p-5">
              <p className="text-sm text-foreground-muted">
                Onboarding status is unavailable. Retry to load it.
              </p>
              <div className="mt-3">
                <Button
                  variant="outline"
                  onClick={() => setReloadTick((tick) => tick + 1)}
                >
                  Retry
                </Button>
              </div>
            </Surface>
          )}

          {!loading && !loadError && !watchingId && state && !showCompleted && !showSkipped && (
            <p className="flex items-center gap-1.5 text-xs text-foreground-muted">
              <Clock className="size-3.5" aria-hidden="true" />
              Generation runs on the real roadmap pipeline. Without a configured
              provider you will get a recoverable error and retry guidance, never
              placeholder content.
            </p>
          )}
        </section>
      </main>
    </div>
  );
}
