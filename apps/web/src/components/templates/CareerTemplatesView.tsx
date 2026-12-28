"use client";

import React, { useCallback, useEffect, useId, useMemo, useRef, useState } from "react";
import { useRouter } from "next/navigation";
import { ArrowLeft, Sparkles } from "lucide-react";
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
  createRoadmapFromTemplate,
  listCareerTemplates,
  type CareerTemplate,
  type MinutesPerDay,
  type OnboardingLevel,
} from "@/lib/onboardingApi";
import {
  ONBOARDING_LEVEL_OPTIONS,
  ONBOARDING_MINUTES_OPTIONS,
  buildTemplateRoadmapSubmission,
  validateTemplateGoal,
} from "@/lib/onboarding";
import { completedRoadmapTarget } from "@/lib/studioGeneration";
import type { JobSnapshot } from "@/lib/roadmapTypes";
import {
  buildDashboardUrl,
  buildWorkspaceUrl,
} from "@/lib/urls";
import { cn } from "@/lib/utils";

export interface CareerTemplatesViewProps {
  /** Preselected template id from the optional `/templates?template=` preview link. */
  initialTemplateId?: string;
  /** Override completion navigation (tests / embedding); defaults to canonical URL. */
  onCompleted?: (workspaceId: string, job: JobSnapshot) => void;
  className?: string;
}

interface SubmittedTemplateRequest {
  templateId: string;
  title: string;
  level: OnboardingLevel;
  minutesPerDay: MinutesPerDay;
  goal: string;
}

/**
 * CareerTemplatesView (Phase 7 §1.3) — curated career path preview and creation.
 *
 * Lists the four backend-curated templates with phases, topics, and textual
 * prerequisite guidance; generates through the real template roadmap endpoint
 * and job API; never fabricates content when no provider is configured.
 */
export function CareerTemplatesView({
  initialTemplateId,
  onCompleted,
  className,
}: CareerTemplatesViewProps) {
  const router = useRouter();
  const fieldId = useId();
  const [templates, setTemplates] = useState<CareerTemplate[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [reloadTick, setReloadTick] = useState(0);
  const [selectedId, setSelectedId] = useState<string | null>(null);
  const [level, setLevel] = useState<OnboardingLevel>("beginner");
  const [minutesPerDay, setMinutesPerDay] = useState<MinutesPerDay>(30);
  const [goal, setGoal] = useState("");
  const [goalError, setGoalError] = useState<string | undefined>(undefined);
  const [submitting, setSubmitting] = useState(false);
  const [generateError, setGenerateError] = useState<string | null>(null);
  const [watchingId, setWatchingId] = useState<string | null>(null);
  const [submitted, setSubmitted] = useState<SubmittedTemplateRequest | null>(null);
  const openedResult = useRef<string | null>(null);
  const keyRef = useRef<{ fingerprint: string; key: string } | null>(null);

  const { job, events, connection, error: jobError, cancel, retry, answer } =
    useRoadmapJob(watchingId);
  const target = completedRoadmapTarget(job);

  useEffect(() => {
    let disposed = false;
    const controller = new AbortController();
    setLoading(true);
    setError(null);
    listCareerTemplates(controller.signal)
      .then((list) => {
        if (disposed) return;
        setTemplates(list);
        setSelectedId((previous) => {
          if (previous && list.some((template) => template.id === previous)) {
            return previous;
          }
          if (
            initialTemplateId &&
            list.some((template) => template.id === initialTemplateId)
          ) {
            return initialTemplateId;
          }
          return list[0]?.id ?? null;
        });
        setLoading(false);
      })
      .catch((failure) => {
        if (disposed) return;
        setError(
          failure instanceof Error
            ? failure.message
            : "Could not load career templates.",
        );
        setLoading(false);
      });
    return () => {
      disposed = true;
      controller.abort();
    };
  }, [reloadTick, initialTemplateId]);

  const selectedTemplate = useMemo(
    () => templates.find((template) => template.id === selectedId) ?? null,
    [templates, selectedId],
  );
  const topicsById = useMemo(() => {
    const map = new Map<string, CareerTemplate["topics"][number]>();
    for (const topic of selectedTemplate?.topics ?? []) map.set(topic.id, topic);
    return map;
  }, [selectedTemplate]);

  const openWorkspace = useCallback(() => {
    if (!target) return;
    if (onCompleted) onCompleted(target.workspaceId, job as JobSnapshot);
    else router.push(buildWorkspaceUrl(target.workspaceId));
  }, [target, onCompleted, router, job]);

  useEffect(() => {
    if (!job || !target || !watchingId || job.id !== watchingId) return;
    if (openedResult.current === job.id) return;
    openedResult.current = job.id;
    openWorkspace();
  }, [job, target, watchingId, openWorkspace]);

  const selectTemplate = (templateId: string) => {
    if (templateId === selectedId) return;
    setSelectedId(templateId);
    setGoal("");
    setGoalError(undefined);
    setGenerateError(null);
    keyRef.current = null;
  };

  const submit = async () => {
    if (!selectedTemplate || submitting) return;
    const validation = validateTemplateGoal(goal);
    if (validation) {
      setGoalError(validation);
      return;
    }
    setGoalError(undefined);
    setGenerateError(null);
    setSubmitting(true);
    try {
      const fingerprint = JSON.stringify({
        templateId: selectedTemplate.id,
        level,
        minutesPerDay,
        goal: goal.trim(),
      });
      if (!keyRef.current || keyRef.current.fingerprint !== fingerprint) {
        keyRef.current = { fingerprint, key: crypto.randomUUID() };
      }
      const started = await createRoadmapFromTemplate(
        selectedTemplate.id,
        buildTemplateRoadmapSubmission({ level, minutesPerDay, goal }),
        keyRef.current.key,
      );
      openedResult.current = null;
      setSubmitted({
        templateId: selectedTemplate.id,
        title: selectedTemplate.title,
        level,
        minutesPerDay,
        goal: goal.trim(),
      });
      setWatchingId(started.id);
    } catch (failure) {
      setGenerateError(
        failure instanceof Error
          ? failure.message
          : "Could not start generation from this template.",
      );
    } finally {
      setSubmitting(false);
    }
  };

  const editRequest = () => {
    openedResult.current = null;
    keyRef.current = null;
    setSubmitted(null);
    setWatchingId(null);
  };

  const levelLabel =
    ONBOARDING_LEVEL_OPTIONS.find((option) => option.value === level)?.label ?? level;
  const minutesLabel =
    ONBOARDING_MINUTES_OPTIONS.find((option) => option.value === minutesPerDay)
      ?.label ?? `${minutesPerDay} min`;

  return (
    <div className={cn("min-h-screen bg-background text-foreground", className)}>
      <header className="flex h-13 shrink-0 items-center justify-between gap-3 border-b border-border-subtle bg-background px-4 sm:px-6">
        <div className="flex items-center gap-2.5">
          <LogoBadge size="sm" />
          <span className="font-display text-lg text-foreground">GraphMind</span>
        </div>
        <Button
          variant="ghost"
          size="sm"
          onClick={() => router.push(buildDashboardUrl())}
        >
          <ArrowLeft className="size-3.5" />
          Back to dashboard
        </Button>
      </header>

      <main className="mx-auto w-full max-w-6xl px-4 py-8 sm:px-8 sm:py-10">
        <section
          aria-labelledby={`${fieldId}-title`}
          className="space-y-6"
          data-testid="career-templates-view"
        >
          <div>
            <Badge variant="secondary">Career path templates</Badge>
            <h1
              id={`${fieldId}-title`}
              className="mt-4 text-xl font-semibold text-foreground"
            >
              Start from a curated career path
            </h1>
            <p className="mt-2 max-w-3xl text-sm leading-6 text-foreground-muted">
              Preview the phases, topics, and prerequisites for each path, then
              launch a real roadmap generation job. You can customize topics in
              the roadmap workspace after generation.
            </p>
          </div>

          {loading && (
            <Surface variant="base" radius="card" className="p-5">
              <p role="status" className="text-sm text-foreground-muted">
                Loading career templates…
              </p>
            </Surface>
          )}

          {error && !loading && (
            <InlineFeedback
              tone="destructive"
              title="Could not load career templates"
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
              {error}
            </InlineFeedback>
          )}

          {!loading && !error && watchingId && (
            <>
              <div className="flex flex-wrap items-center justify-between gap-2">
                <p className="text-sm text-foreground-muted">
                  {submitted
                    ? `${submitted.title} · ${levelLabel} · ${minutesLabel}${
                        submitted.goal ? ` · ${submitted.goal}` : ""
                      }`
                    : "Generating your roadmap"}
                </p>
                <Button variant="outline" size="sm" onClick={editRequest}>
                  <ArrowLeft className="size-3.5" />
                  Back to templates
                </Button>
              </div>
              <JobGenerationPanel
                job={job}
                events={events}
                connection={connection}
                error={jobError}
                onCancel={cancel}
                onRetry={retry}
                onAnswer={answer}
                onBackground={() => router.push(buildDashboardUrl())}
                onOpenWorkspace={target ? openWorkspace : undefined}
                onEditRequest={
                  job && ["failed", "canceled"].includes(job.status)
                    ? editRequest
                    : undefined
                }
                editLabel="Edit template request"
                workspaceId={completedWorkspaceId(job)}
              />
            </>
          )}

          {!loading && !error && !watchingId && selectedTemplate && (
            <div className="grid gap-6 lg:grid-cols-[minmax(0,18rem)_minmax(0,1fr)]">
              <nav aria-label="Career templates" className="min-w-0">
                <ul className="grid gap-2 sm:grid-cols-2 lg:grid-cols-1">
                  {templates.map((template) => {
                    const selected = template.id === selectedTemplate.id;
                    return (
                      <li key={template.id}>
                        <Button
                          type="button"
                          variant={selected ? "secondary" : "outline"}
                          aria-pressed={selected}
                          className="h-auto w-full justify-start whitespace-normal p-3 text-left"
                          onClick={() => selectTemplate(template.id)}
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
              </nav>

              <div className="min-w-0 space-y-5">
                <Surface
                  variant="base"
                  radius="card"
                  className="space-y-4 p-5"
                  aria-labelledby={`${fieldId}-preview-title`}
                >
                  <div className="flex flex-wrap items-center gap-2">
                    <Badge variant="outline">{selectedTemplate.category}</Badge>
                    <h2
                      id={`${fieldId}-preview-title`}
                      className="text-lg font-semibold text-foreground"
                    >
                      {selectedTemplate.title}
                    </h2>
                  </div>
                  <p className="text-sm leading-6 text-foreground-muted">
                    {selectedTemplate.summary}
                  </p>
                  <p className="text-sm leading-6 text-foreground">
                    <span className="font-medium">Outcome:</span>{" "}
                    {selectedTemplate.outcome}
                  </p>

                  <section aria-labelledby={`${fieldId}-phases-title`}>
                    <h3
                      id={`${fieldId}-phases-title`}
                      className="text-sm font-semibold text-foreground"
                    >
                      Phases and prerequisites
                    </h3>
                    <ol className="mt-3 space-y-3">
                      {selectedTemplate.phases.map((phase, index) => (
                        <li
                          key={phase.id}
                          className="rounded-xl border border-border-subtle bg-background-secondary p-3"
                        >
                          <div className="flex items-baseline gap-2">
                            <span className="font-mono text-2xs text-foreground-subtle">
                              {index + 1}
                            </span>
                            <h4 className="text-sm font-semibold text-foreground">
                              {phase.title}
                            </h4>
                          </div>
                          <p className="mt-1 text-xs text-foreground-muted">
                            {phase.summary}
                          </p>
                          <ul className="mt-2 space-y-2">
                            {phase.topicIds.map((topicId) => {
                              const topic = topicsById.get(topicId);
                              if (!topic) return null;
                              const prerequisiteTitles = topic.prerequisites.map(
                                (prerequisiteId) =>
                                  topicsById.get(prerequisiteId)?.title ??
                                  prerequisiteId,
                              );
                              return (
                                <li
                                  key={topic.id}
                                  className="rounded-lg border border-border-subtle bg-surface p-2.5"
                                >
                                  <div className="flex flex-wrap items-center justify-between gap-2">
                                    <span className="text-sm font-medium text-foreground">
                                      {topic.title}
                                    </span>
                                    <span className="text-2xs text-foreground-subtle">
                                      {topic.estimatedMinutes} min
                                    </span>
                                  </div>
                                  <p className="mt-1 text-xs text-foreground-muted">
                                    {topic.summary}
                                  </p>
                                  <p className="mt-1 text-xs text-foreground-muted">
                                    {prerequisiteTitles.length > 0
                                      ? `Prerequisites: ${prerequisiteTitles.join(", ")}`
                                      : "No prerequisites — start here"}
                                  </p>
                                </li>
                              );
                            })}
                          </ul>
                        </li>
                      ))}
                    </ol>
                  </section>
                </Surface>

                <Surface
                  variant="base"
                  radius="card"
                  className="space-y-4 p-5"
                  aria-labelledby={`${fieldId}-create-title`}
                >
                  <div>
                    <h3
                      id={`${fieldId}-create-title`}
                      className="text-base font-semibold text-foreground"
                    >
                      Generate a roadmap from this template
                    </h3>
                    <p className="mt-1 text-xs leading-5 text-foreground-muted">
                      Starts a real roadmap generation job with this template
                      provenance persisted. You can customize topics in the
                      roadmap workspace after generation.
                    </p>
                  </div>

                  {generateError && (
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
                      {generateError}
                    </InlineFeedback>
                  )}

                  <fieldset className="space-y-2">
                    <legend className="text-sm font-medium text-foreground">
                      Your level
                    </legend>
                    <SegmentedTabs
                      ariaLabel="Template level"
                      value={level}
                      onChange={(value) => setLevel(value as OnboardingLevel)}
                      items={ONBOARDING_LEVEL_OPTIONS.map((option) => ({
                        id: option.value,
                        label: option.label,
                      }))}
                    />
                  </fieldset>

                  <fieldset className="space-y-2">
                    <legend className="text-sm font-medium text-foreground">
                      Time per day
                    </legend>
                    <SegmentedTabs
                      ariaLabel="Template time per day"
                      value={String(minutesPerDay)}
                      onChange={(value) =>
                        setMinutesPerDay(Number(value) as MinutesPerDay)
                      }
                      items={ONBOARDING_MINUTES_OPTIONS.map((option) => ({
                        id: String(option.value),
                        label: option.label,
                      }))}
                    />
                    <p className="text-xs text-foreground-muted">
                      Your exact minutes per day are saved and used to pace the
                      roadmap.
                    </p>
                  </fieldset>

                  <div className="space-y-2">
                    <label
                      htmlFor={`${fieldId}-goal`}
                      className="block text-sm font-medium text-foreground"
                    >
                      Customize your goal{" "}
                      <span className="font-normal text-foreground-muted">
                        · optional
                      </span>
                    </label>
                    <Textarea
                      id={`${fieldId}-goal`}
                      value={goal}
                      maxLength={8000}
                      placeholder="Add a personal goal or focus for this template"
                      invalid={Boolean(goalError)}
                      errorMessage={goalError}
                      onChange={(event) => {
                        setGoal(event.target.value);
                        setGoalError(undefined);
                      }}
                    />
                  </div>

                  <div className="flex justify-end">
                    <Button
                      type="button"
                      loading={submitting}
                      loadingLabel="Starting generation"
                      onClick={() => void submit()}
                    >
                      <Sparkles className="size-4" />
                      Create roadmap from this template
                    </Button>
                  </div>
                </Surface>
              </div>
            </div>
          )}

          {!loading && !error && !watchingId && !selectedTemplate && (
            <Surface variant="base" radius="card" className="p-5">
              <p className="text-sm text-foreground-muted">
                No career templates are available yet.
              </p>
            </Surface>
          )}
        </section>
      </main>
    </div>
  );
}

/** Completed job result workspace id, when present (for settings guidance). */
function completedWorkspaceId(job: JobSnapshot | null): string | null {
  return job?.status === "completed" && job.result
    ? job.result.workspaceId
    : null;
}
