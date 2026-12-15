"use client";

import React, { useCallback, useEffect, useRef, useState } from "react";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { BookOpen, CalendarClock, Check, Circle, Clock } from "lucide-react";
import { Badge } from "@/components/ui/badge";
import { Button, buttonVariants } from "@/components/ui/button";
import { EmptyState, InlineFeedback } from "@/components/ui/feedback";
import { Input } from "@/components/ui/input";
import { Surface } from "@/components/ui/surface";
import { ApiError } from "@/lib/apiClient";
import { openTopicSession } from "@/lib/roadmapApi";
import {
  buildChatUrl,
  buildNodeUrl,
  buildWorkspaceUrl,
} from "@/lib/urls";
import {
  createStudyPlan,
  deriveDailyStudyMinutes,
  getLatestStudyPlan,
  updateStudyPlan,
  updateStudyPlanItem,
  type PlannerTargetRef,
  type StudyPlan,
  type StudyPlanItem,
  type StudyPlanItemKind,
} from "@/lib/plannerApi";
import { usePreferences } from "@/context/PreferencesContext";
import { cn } from "@/lib/utils";

function kindLabel(kind: StudyPlanItemKind): string {
  switch (kind) {
    case "review":
      return "Review";
    case "lesson":
      return "Lesson";
    case "quiz":
      return "Quiz";
    case "concept":
      return "New concept";
  }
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

function actionLabel(item: StudyPlanItem): string {
  if (item.targetKind === "topic") return "Start lesson";
  if (item.kind === "review") {
    return item.targetKind === "flashcard" ? "Review flashcards" : "Review concept";
  }
  if (item.kind === "lesson") return "Open lesson";
  if (item.kind === "quiz") return "Open quiz";
  return "Open concept";
}

function newIdempotencyKey(): string {
  if (typeof crypto !== "undefined" && typeof crypto.randomUUID === "function") {
    return crypto.randomUUID();
  }
  return `planner-${Date.now()}-${Math.random().toString(16).slice(2)}`;
}

export interface StudyPlannerViewProps {
  workspaceId: string;
}

export function StudyPlannerView({ workspaceId }: StudyPlannerViewProps) {
  const router = useRouter();
  const { preferences } = usePreferences();
  const defaultMinutes = deriveDailyStudyMinutes(preferences.defaultStudyHours);
  const [minutes, setMinutes] = useState<string>(() => String(defaultMinutes));
  const editedMinutesRef = useRef(false);

  const [plan, setPlan] = useState<StudyPlan | null>(null);
  const [loadingPlan, setLoadingPlan] = useState(true);
  const [loadError, setLoadError] = useState<string | null>(null);
  const [formError, setFormError] = useState<string | null>(null);
  const [actionError, setActionError] = useState<string | null>(null);
  const [generating, setGenerating] = useState(false);
  const [updatingPlan, setUpdatingPlan] = useState(false);
  const [pendingItemIds, setPendingItemIds] = useState<Set<string>>(new Set());
  const [startingTopicId, setStartingTopicId] = useState<string | null>(null);
  const requestIdRef = useRef(0);

  useEffect(() => {
    if (!editedMinutesRef.current) {
      setMinutes(String(defaultMinutes));
    }
  }, [defaultMinutes]);

  const loadPlan = useCallback(async () => {
    const requestId = ++requestIdRef.current;
    setLoadingPlan(true);
    setLoadError(null);
    try {
      const latest = await getLatestStudyPlan(workspaceId);
      if (requestId === requestIdRef.current) setPlan(latest);
    } catch (error) {
      if (requestId !== requestIdRef.current) return;
      if (error instanceof ApiError && error.status === 404) {
        setPlan(null);
      } else {
        setLoadError(
          error instanceof Error ? error.message : "Could not load your saved plan.",
        );
      }
    } finally {
      if (requestId === requestIdRef.current) setLoadingPlan(false);
    }
  }, [workspaceId]);

  useEffect(() => {
    void loadPlan();
  }, [loadPlan]);

  function setQuickMinutes(value: number) {
    editedMinutesRef.current = true;
    setMinutes(String(value));
    setFormError(null);
  }

  async function handleGenerate(event: React.FormEvent<HTMLFormElement>) {
    event.preventDefault();
    setFormError(null);
    setActionError(null);
    const parsed = Number(minutes);
    if (!Number.isInteger(parsed) || parsed < 5 || parsed > 240) {
      setFormError("Enter a whole number of minutes between 5 and 240.");
      return;
    }
    setGenerating(true);
    try {
      const created = await createStudyPlan(workspaceId, parsed);
      setPlan(created);
    } catch (error) {
      setActionError(
        error instanceof Error ? error.message : "Could not generate a study plan.",
      );
    } finally {
      setGenerating(false);
    }
  }

  async function handleToggleItem(item: StudyPlanItem) {
    if (!plan || pendingItemIds.has(item.id)) return;
    const completed = !item.completed;
    const previous = plan;
    setActionError(null);
    setPendingItemIds((prev) => new Set(prev).add(item.id));
    setPlan((prev) =>
      prev
        ? {
            ...prev,
            items: prev.items.map((entry) =>
              entry.id === item.id
                ? {
                    ...entry,
                    completed,
                    completedAt: completed ? new Date().toISOString() : null,
                  }
                : entry,
            ),
          }
        : prev,
    );
    try {
      const updated = await updateStudyPlanItem(
        workspaceId,
        plan.id,
        item.id,
        completed,
      );
      setPlan(updated);
    } catch (error) {
      setPlan(previous);
      setActionError(
        error instanceof Error ? error.message : "Could not update that step.",
      );
    } finally {
      setPendingItemIds((prev) => {
        const next = new Set(prev);
        next.delete(item.id);
        return next;
      });
    }
  }

  async function handleTogglePlan() {
    if (!plan || updatingPlan) return;
    const completed = !plan.completed;
    const previous = plan;
    setActionError(null);
    setUpdatingPlan(true);
    setPlan((prev) =>
      prev
        ? {
            ...prev,
            completed,
            completedAt: completed ? new Date().toISOString() : null,
          }
        : prev,
    );
    try {
      const updated = await updateStudyPlan(workspaceId, plan.id, completed);
      setPlan(updated);
    } catch (error) {
      setPlan(previous);
      setActionError(
        error instanceof Error ? error.message : "Could not update your plan.",
      );
    } finally {
      setUpdatingPlan(false);
    }
  }

  async function handleStartTopic(topicId: string) {
    if (startingTopicId) return;
    setActionError(null);
    setStartingTopicId(topicId);
    try {
      const session = await openTopicSession(
        workspaceId,
        topicId,
        newIdempotencyKey(),
      );
      router.push(buildChatUrl(workspaceId, session.chatId));
    } catch (error) {
      setActionError(
        error instanceof Error ? error.message : "Could not open this lesson.",
      );
    } finally {
      setStartingTopicId(null);
    }
  }

  const completedCount = plan?.items.filter((item) => item.completed).length ?? 0;

  return (
    <div className="flex h-full w-full flex-col overflow-y-auto bg-background">
      <div className="mx-auto flex w-full max-w-3xl flex-col gap-6 p-4 sm:p-6">
        <div className="space-y-1">
          <h1 className="text-xl font-semibold tracking-tight text-foreground">
            Study session planner
          </h1>
          <p className="text-sm text-foreground-muted">
            Tell us how much time you have today and we&apos;ll build a focused plan from
            your due reviews, recent lessons, quiz history, and roadmap.
          </p>
        </div>

        <Surface variant="base" radius="card" className="p-4">
          <form onSubmit={handleGenerate} className="space-y-3" noValidate>
            <div className="space-y-1.5">
              <label
                htmlFor="planner-minutes"
                className="text-sm font-medium text-foreground"
              >
                Available minutes today
              </label>
              <div className="flex flex-col gap-2 sm:flex-row sm:items-start">
                <div className="sm:w-40">
                  <Input
                    id="planner-minutes"
                    type="number"
                    min={5}
                    max={240}
                    step={1}
                    inputMode="numeric"
                    value={minutes}
                    onChange={(event) => {
                      editedMinutesRef.current = true;
                      setMinutes(event.target.value);
                      setFormError(null);
                    }}
                    startIcon={<Clock className="size-4" aria-hidden="true" />}
                    invalid={Boolean(formError)}
                  />
                </div>
                <Button
                  type="submit"
                  loading={generating}
                  loadingLabel="Generating study plan"
                >
                  {plan ? "Regenerate plan" : "Build my plan"}
                </Button>
              </div>
              <p className="text-xs text-foreground-muted">
                Between 5 and 240 minutes. Defaults to your study-hours preference.
              </p>
              {formError && (
                <p role="alert" className="text-xs text-destructive">
                  {formError}
                </p>
              )}
            </div>
            <div className="flex flex-wrap items-center gap-2">
              <span className="text-xs text-foreground-muted">Quick pick:</span>
              {[15, 30, 60].map((value) => (
                <Button
                  key={value}
                  type="button"
                  size="sm"
                  variant={Number(minutes) === value ? "secondary" : "outline"}
                  aria-pressed={Number(minutes) === value}
                  onClick={() => setQuickMinutes(value)}
                >
                  {value} min
                </Button>
              ))}
            </div>
          </form>
        </Surface>

        {actionError && (
          <InlineFeedback
            tone="destructive"
            title="Action failed"
            action={
              <Button size="sm" variant="secondary" onClick={() => setActionError(null)}>
                Dismiss
              </Button>
            }
          >
            {actionError}
          </InlineFeedback>
        )}

        {loadingPlan ? (
          <p role="status" className="text-sm text-foreground-muted">
            Loading your saved plan…
          </p>
        ) : loadError ? (
          <InlineFeedback
            tone="destructive"
            title="Could not load your saved plan"
            action={
              <Button size="sm" variant="secondary" onClick={() => void loadPlan()}>
                Retry
              </Button>
            }
          >
            {loadError}
          </InlineFeedback>
        ) : plan ? (
          <Surface variant="base" radius="card" className="space-y-4 p-4">
            <div className="flex flex-wrap items-start justify-between gap-3">
              <div className="space-y-1">
                <div className="flex flex-wrap items-center gap-2">
                  <h2 className="text-lg font-semibold text-foreground">
                    {plan.availableMinutes}-minute plan
                  </h2>
                  <Badge variant={plan.completed ? "success" : "secondary"}>
                    {plan.completed ? "Completed" : "In progress"}
                  </Badge>
                </div>
                <p className="text-sm text-foreground-muted">
                  {completedCount} of {plan.items.length} steps complete ·{" "}
                  {plan.totalMinutes} of {plan.availableMinutes} min scheduled
                </p>
              </div>
              {plan.items.length > 0 && (
                <Button
                  variant={plan.completed ? "outline" : "secondary"}
                  size="sm"
                  loading={updatingPlan}
                  loadingLabel="Updating plan"
                  onClick={() => void handleTogglePlan()}
                >
                  {plan.completed ? "Reopen session" : "Mark session complete"}
                </Button>
              )}
            </div>

            {plan.completed && (
              <InlineFeedback tone="success" title="Session complete">
                Nice work — check off anything you revisited or generate a fresh plan when
                you are ready.
              </InlineFeedback>
            )}

            {plan.items.length === 0 ? (
              <EmptyState
                icon={<BookOpen className="size-5" aria-hidden="true" />}
                title="Nothing to study yet"
                description="Add a lesson, flashcards, concepts, or a roadmap topic to this workspace, then regenerate your plan."
                action={
                  <Link
                    href={buildWorkspaceUrl(workspaceId)}
                    className={buttonVariants({ variant: "secondary", size: "sm" })}
                  >
                    Open workspace
                  </Link>
                }
              />
            ) : (
              <ol className="space-y-2">
                {plan.items.map((item, index) => {
                  const isTopic =
                    item.targetKind === "topic" && Boolean(item.targetRef.topicId);
                  const href = targetHref(workspaceId, item.targetRef);
                  const pending = pendingItemIds.has(item.id);
                  return (
                    <li key={item.id}>
                      <Surface
                        variant="base"
                        radius="widget"
                        className={cn("p-3", item.completed && "bg-background-secondary")}
                      >
                        <div className="flex items-start gap-3">
                          <Button
                            type="button"
                            variant={item.completed ? "secondary" : "outline"}
                            size="icon-sm"
                            aria-label={
                              item.completed
                                ? `Mark "${item.title}" as not complete`
                                : `Mark "${item.title}" as complete`
                            }
                            aria-pressed={item.completed}
                            loading={pending}
                            loadingLabel="Saving step"
                            onClick={() => void handleToggleItem(item)}
                            className="mt-0.5 shrink-0"
                          >
                            {item.completed ? (
                              <Check className="size-3.5" aria-hidden="true" />
                            ) : (
                              <Circle className="size-3.5" aria-hidden="true" />
                            )}
                          </Button>
                          <div className="min-w-0 flex-1 space-y-1">
                            <div className="flex flex-wrap items-center gap-2">
                              <span className="text-xs font-medium uppercase tracking-wide text-foreground-muted">
                                Step {index + 1}
                              </span>
                              <Badge variant="secondary">{kindLabel(item.kind)}</Badge>
                              <Badge variant="outline">{item.minutes} min</Badge>
                            </div>
                            <h3
                              className={cn(
                                "text-sm font-medium text-foreground",
                                item.completed && "text-foreground-muted line-through",
                              )}
                            >
                              {item.title}
                            </h3>
                            <p className="text-xs text-foreground-muted">{item.reason}</p>
                            <div className="pt-1">
                              {isTopic ? (
                                <Button
                                  variant="secondary"
                                  size="sm"
                                  loading={startingTopicId === item.targetRef.topicId}
                                  loadingLabel="Opening lesson"
                                  onClick={() =>
                                    void handleStartTopic(item.targetRef.topicId as string)
                                  }
                                >
                                  {actionLabel(item)}
                                </Button>
                              ) : (
                                <Link
                                  href={href}
                                  className={buttonVariants({ variant: "secondary", size: "sm" })}
                                >
                                  {actionLabel(item)}
                                </Link>
                              )}
                            </div>
                          </div>
                        </div>
                      </Surface>
                    </li>
                  );
                })}
              </ol>
            )}
          </Surface>
        ) : (
          <EmptyState
            icon={<CalendarClock className="size-5" aria-hidden="true" />}
            title="No study plan yet"
            description="Enter your available minutes above and build a plan grounded in this workspace's learning state."
          />
        )}
      </div>
    </div>
  );
}
