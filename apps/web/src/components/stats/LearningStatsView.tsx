"use client";

import React, { useCallback, useEffect, useMemo, useState } from "react";
import {
  Award,
  BarChart3,
  BookOpen,
  CheckCircle2,
  Flame,
  RefreshCw,
  Snowflake,
  Sparkles,
  Target,
} from "lucide-react";

import { Badge, type BadgeProps } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { EmptyState, InlineFeedback } from "@/components/ui/feedback";
import { Skeleton } from "@/components/ui/skeleton";
import { Surface } from "@/components/ui/surface";
import {
  getLearningStatsDashboard,
  applyLearningStreakFreeze,
  type ConsistencyDay,
  type ConsistencyWeek,
  type LearningStatsDashboard,
  type StreakState,
  type StreakStatus,
} from "@/lib/learningStatsApi";

export interface LearningStatsViewProps {
  workspaceId: string;
}

const STREAK_META: Record<
  StreakState,
  {
    label: string;
    variant: NonNullable<BadgeProps["variant"]>;
    description: string;
  }
> = {
  active: {
    label: "Active",
    variant: "success",
    description:
      "You completed a meaningful learning action today. Keep the momentum going.",
  },
  at_risk: {
    label: "At risk",
    variant: "warning",
    description:
      "You have not completed today's activity yet. One action today keeps your streak alive.",
  },
  frozen: {
    label: "Frozen",
    variant: "info",
    description:
      "A weekly streak freeze protected a missed day. Complete an activity today to resume your streak.",
  },
  broken: {
    label: "Broken",
    variant: "destructive",
    description:
      "Your streak was broken by a missed day. One meaningful activity today starts a new streak.",
  },
};

const LEVEL_CLASSES = [
  "border-border-subtle bg-background-secondary",
  "border-border-subtle bg-muted",
  "border-primary/30 bg-primary/30",
  "border-primary/60 bg-primary/60",
  "border-primary bg-primary",
];

function formatDate(value: string | null | undefined): string {
  if (!value) return "—";
  const parsed = new Date(`${value.slice(0, 10)}T00:00:00Z`);
  if (Number.isNaN(parsed.getTime())) return value;
  return new Intl.DateTimeFormat("en-US", {
    timeZone: "UTC",
    month: "short",
    day: "numeric",
    year: "numeric",
  }).format(parsed);
}

function formatShortDate(value: string): string {
  const parsed = new Date(`${value}T00:00:00Z`);
  if (Number.isNaN(parsed.getTime())) return value;
  return new Intl.DateTimeFormat("en-US", {
    timeZone: "UTC",
    month: "short",
    day: "numeric",
  }).format(parsed);
}

function weekTotals(week: ConsistencyWeek): { activeDays: number; actions: number } {
  return week.days.reduce(
    (totals, day) => ({
      activeDays: totals.activeDays + (day.count > 0 ? 1 : 0),
      actions: totals.actions + day.count,
    }),
    { activeDays: 0, actions: 0 },
  );
}

function consistencySummary(weeks: ConsistencyWeek[], totalActiveDays: number): string {
  const actions = weeks.reduce(
    (sum, week) => sum + week.days.reduce((weekSum, day) => weekSum + day.count, 0),
    0,
  );
  return `12-week learning activity chart: ${totalActiveDays} active days and ${actions} actions recorded.`;
}

function DayCell({ day }: { day: ConsistencyDay }) {
  const level = Math.max(0, Math.min(4, day.level));
  const label = `${formatDate(day.date)}: ${day.count} ${
    day.count === 1 ? "activity" : "activities"
  }${day.isToday ? " (today)" : ""}${day.isFuture ? " (upcoming)" : ""}`;
  return (
    <div
      data-testid={`consistency-cell-${day.date}`}
      data-level={level}
      title={label}
      className={`size-3.5 rounded-sm border ${LEVEL_CLASSES[level]} ${
        day.isToday ? "ring-2 ring-primary ring-offset-1 ring-offset-background" : ""
      } ${day.isFuture ? "opacity-40" : ""}`}
    />
  );
}

export function LearningStatsView({ workspaceId }: LearningStatsViewProps) {
  const [dashboard, setDashboard] = useState<LearningStatsDashboard | null>(null);
  const [isLoading, setIsLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [isFreezing, setIsFreezing] = useState(false);
  const [freezeError, setFreezeError] = useState<string | null>(null);

  const load = useCallback(async () => {
    if (!workspaceId) {
      setDashboard(null);
      setIsLoading(false);
      setError("No workspace is selected.");
      return;
    }
    setIsLoading(true);
    setError(null);
    try {
      const data = await getLearningStatsDashboard(workspaceId);
      setDashboard(data);
    } catch (err: unknown) {
      setError(err instanceof Error ? err.message : "Failed to load learning stats.");
    } finally {
      setIsLoading(false);
    }
  }, [workspaceId]);

  useEffect(() => {
    let cancelled = false;
    const run = async () => {
      if (!workspaceId) {
        setDashboard(null);
        setIsLoading(false);
        setError("No workspace is selected.");
        return;
      }
      setIsLoading(true);
      setError(null);
      setFreezeError(null);
      try {
        const data = await getLearningStatsDashboard(workspaceId);
        if (!cancelled) setDashboard(data);
      } catch (err: unknown) {
        if (!cancelled) {
          setError(err instanceof Error ? err.message : "Failed to load learning stats.");
        }
      } finally {
        if (!cancelled) setIsLoading(false);
      }
    };
    void run();
    return () => {
      cancelled = true;
    };
  }, [workspaceId]);

  const handleUseFreeze = async () => {
    if (!dashboard || isFreezing) return;
    setIsFreezing(true);
    setFreezeError(null);
    try {
      const updated: StreakStatus = await applyLearningStreakFreeze(workspaceId);
      setDashboard((previous) =>
        previous ? { ...previous, streak: updated } : previous,
      );
    } catch (err: unknown) {
      setFreezeError(
        err instanceof Error ? err.message : "Failed to use the weekly streak freeze.",
      );
    } finally {
      setIsFreezing(false);
    }
  };

  const hasAnyActivity = useMemo(() => {
    if (!dashboard) return false;
    return (
      dashboard.today.totalActions > 0 ||
      dashboard.consistency.totalActiveDays > 0 ||
      dashboard.streak.longest > 0 ||
      dashboard.masteryMovement.concepts.length > 0
    );
  }, [dashboard]);

  if (isLoading) {
    return (
      <main
        aria-label="Learning Stats"
        className="flex-1 overflow-y-auto bg-background"
      >
        <div
          role="status"
          aria-live="polite"
          className="mx-auto flex w-full max-w-5xl flex-col gap-4 px-4 py-6 sm:px-6"
        >
          <span className="sr-only">Loading learning stats…</span>
          <div className="grid gap-4 lg:grid-cols-2">
            <Skeleton label="" aria-hidden="true" className="h-44 rounded-2xl" />
            <Skeleton label="" aria-hidden="true" className="h-44 rounded-2xl" />
          </div>
          <Skeleton label="" aria-hidden="true" className="h-56 rounded-2xl" />
          <div className="grid gap-4 lg:grid-cols-2">
            <Skeleton label="" aria-hidden="true" className="h-36 rounded-2xl" />
            <Skeleton label="" aria-hidden="true" className="h-36 rounded-2xl" />
          </div>
        </div>
      </main>
    );
  }

  if (error || !dashboard) {
    return (
      <main
        aria-label="Learning Stats"
        className="flex-1 overflow-y-auto bg-background"
      >
        <div className="mx-auto flex w-full max-w-5xl flex-col gap-4 px-4 py-6 sm:px-6">
          <InlineFeedback
            tone="destructive"
            title="Could not load learning stats"
            action={
              <Button variant="outline" size="sm" onClick={() => void load()}>
                <RefreshCw className="size-3.5" aria-hidden="true" />
                Retry
              </Button>
            }
          >
            {error || "Learning stats are unavailable right now."}
          </InlineFeedback>
        </div>
      </main>
    );
  }

  const { today, consistency, masteryMovement, dueReviews, streak } = dashboard;
  const streakMeta = STREAK_META[streak.state];
  const freezeDescription = streak.canUseFreeze
    ? `Use your once-per-week freeze to protect ${formatDate(streak.freezeTargetDate)}.`
    : streak.freezeUsedThisWeek
      ? "You have used your streak freeze for this ISO week. Another becomes available next week."
      : "Freezes protect a missed past day. Nothing missed can be protected right now.";
  const freezeButtonLabel = isFreezing
    ? "Applying freeze…"
    : streak.canUseFreeze
      ? "Use streak freeze"
      : streak.freezeUsedThisWeek
        ? "Freeze used this week"
        : "Streak freeze unavailable";

  return (
    <main
      aria-label="Learning Stats"
      className="flex-1 overflow-y-auto bg-background"
    >
      <div className="mx-auto flex w-full max-w-5xl flex-col gap-4 px-4 py-6 sm:px-6">
        {!hasAnyActivity && (
          <EmptyState
            icon={<BarChart3 className="size-6" aria-hidden="true" />}
            title="No learning activity yet"
            description="Explore a topic or node, review a flashcard, or complete a quiz to start building your persisted learning history and streak."
          />
        )}

        <div className="grid gap-4 lg:grid-cols-[minmax(0,1.35fr)_minmax(0,1fr)]">
          <Surface
            variant="base"
            radius="card"
            className="p-4 sm:p-5"
            aria-labelledby="today-session-heading"
          >
            <div className="flex flex-wrap items-start justify-between gap-2">
              <div className="flex items-center gap-2">
                <Target className="size-4 text-primary" aria-hidden="true" />
                <h2
                  id="today-session-heading"
                  className="text-sm font-semibold text-foreground"
                >
                  Today&apos;s session
                </h2>
              </div>
              <span className="text-xs text-foreground-muted">
                {formatDate(today.date)}
              </span>
            </div>

            <dl className="mt-4 grid grid-cols-2 gap-3 sm:grid-cols-4">
              <div className="rounded-xl border border-border-subtle bg-background-secondary p-3">
                <dt className="text-xs text-foreground-muted">Topics covered</dt>
                <dd className="mt-1 text-xl font-semibold text-foreground">
                  {today.topicsCovered}
                </dd>
              </div>
              <div className="rounded-xl border border-border-subtle bg-background-secondary p-3">
                <dt className="text-xs text-foreground-muted">Questions asked</dt>
                <dd className="mt-1 text-xl font-semibold text-foreground">
                  {today.questionsAsked}
                </dd>
              </div>
              <div className="rounded-xl border border-border-subtle bg-background-secondary p-3">
                <dt className="text-xs text-foreground-muted">Flashcards reviewed</dt>
                <dd className="mt-1 text-xl font-semibold text-foreground">
                  {today.flashcardsReviewed}
                </dd>
              </div>
              <div className="rounded-xl border border-border-subtle bg-background-secondary p-3">
                <dt className="text-xs text-foreground-muted">Quizzes completed</dt>
                <dd className="mt-1 text-xl font-semibold text-foreground">
                  {today.quizzesCompleted}
                </dd>
              </div>
            </dl>

            <p className="mt-3 text-xs text-foreground-muted">
              {today.isActive
                ? `${today.totalActions} meaningful ${
                    today.totalActions === 1 ? "action" : "actions"
                  } recorded today.`
                : "No qualifying learning action recorded today yet."}
            </p>
          </Surface>

          <Surface
            variant="base"
            radius="card"
            className="flex flex-col p-4 sm:p-5"
            aria-labelledby="streak-heading"
          >
            <div className="flex items-center justify-between gap-2">
              <div className="flex items-center gap-2">
                <Flame className="size-4 text-primary" aria-hidden="true" />
                <h2 id="streak-heading" className="text-sm font-semibold text-foreground">
                  Daily streak
                </h2>
              </div>
              <Badge variant={streakMeta.variant}>{streakMeta.label}</Badge>
            </div>

            <div className="mt-4 flex items-baseline gap-2">
              <span className="text-xl font-semibold text-foreground">{streak.current}</span>
              <span className="text-sm text-foreground-muted">
                {streak.current === 1 ? "day current" : "days current"}
              </span>
              <span className="ml-auto text-xs text-foreground-muted">
                Longest: {streak.longest}
              </span>
            </div>
            <p className="mt-2 text-xs leading-relaxed text-foreground-muted">
              {streakMeta.description}
            </p>
            <p className="mt-2 text-xs text-foreground-muted">
              Last qualifying day: {formatDate(streak.lastQualifyingDate)}
            </p>

            <div className="mt-4 space-y-2 border-t border-border-subtle pt-4">
              <p id="streak-freeze-help" className="text-xs text-foreground-muted">
                {freezeDescription}
              </p>
              <Button
                variant="outline"
                size="sm"
                onClick={() => void handleUseFreeze()}
                disabled={!streak.canUseFreeze || isFreezing}
                loading={isFreezing}
                aria-describedby="streak-freeze-help"
              >
                <Snowflake className="size-3.5" aria-hidden="true" />
                {freezeButtonLabel}
              </Button>
              {freezeError && (
                <InlineFeedback tone="destructive" title="Could not use streak freeze">
                  {freezeError}
                </InlineFeedback>
              )}
            </div>
          </Surface>
        </div>

        <Surface
          variant="base"
          radius="card"
          className="p-4 sm:p-5"
          aria-labelledby="consistency-heading"
        >
          <div className="flex flex-wrap items-center justify-between gap-2">
            <div className="flex items-center gap-2">
              <BookOpen className="size-4 text-primary" aria-hidden="true" />
              <h2
                id="consistency-heading"
                className="text-sm font-semibold text-foreground"
              >
                Weekly consistency
              </h2>
            </div>
            <Badge variant="secondary">
              {consistency.totalActiveDays} active{" "}
              {consistency.totalActiveDays === 1 ? "day" : "days"} in 12 weeks
            </Badge>
          </div>

          <div
            role="img"
            aria-label={consistencySummary(consistency.weeks, consistency.totalActiveDays)}
            className="mt-4 overflow-x-auto pb-2"
          >
            <div className="flex min-w-max gap-1">
              {consistency.weeks.map((week) => (
                <div key={week.weekStart} className="flex flex-col gap-1">
                  {week.days.map((day) => (
                    <DayCell key={day.date} day={day} />
                  ))}
                </div>
              ))}
            </div>
          </div>

          <div className="mt-2 flex items-center gap-2 text-xs text-foreground-muted">
            <span>Less</span>
            {[0, 1, 2, 3, 4].map((level) => (
              <span
                key={level}
                aria-hidden="true"
                className={`size-3 rounded-sm border ${LEVEL_CLASSES[level]}`}
              />
            ))}
            <span>More</span>
            <span className="ml-auto">
              {formatShortDate(consistency.windowStart)} –{" "}
              {formatShortDate(consistency.windowEnd)}
            </span>
          </div>

          <div className="mt-4 overflow-x-auto">
            <table className="w-full min-w-64 border-collapse text-left text-xs">
              <caption className="pb-2 text-left text-xs text-foreground-muted">
                Weekly consistency summary (text alternative to the activity grid)
              </caption>
              <thead>
                <tr className="border-b border-border-subtle text-foreground-muted">
                  <th scope="col" className="py-1.5 pr-3 font-medium">
                    Week of
                  </th>
                  <th scope="col" className="py-1.5 pr-3 font-medium">
                    Active days
                  </th>
                  <th scope="col" className="py-1.5 font-medium">
                    Actions
                  </th>
                </tr>
              </thead>
              <tbody>
                {consistency.weeks.map((week) => {
                  const totals = weekTotals(week);
                  return (
                    <tr key={week.weekStart} className="border-b border-border-subtle last:border-b-0">
                      <th scope="row" className="py-1.5 pr-3 font-normal text-foreground">
                        {formatShortDate(week.weekStart)}
                      </th>
                      <td className="py-1.5 pr-3 text-foreground-muted">
                        {totals.activeDays} / 7
                      </td>
                      <td className="py-1.5 text-foreground-muted">{totals.actions}</td>
                    </tr>
                  );
                })}
              </tbody>
            </table>
          </div>
        </Surface>

        <div className="grid gap-4 lg:grid-cols-2">
          <Surface
            variant="base"
            radius="card"
            className="p-4 sm:p-5"
            aria-labelledby="mastery-heading"
          >
            <div className="flex items-center gap-2">
              <Sparkles className="size-4 text-primary" aria-hidden="true" />
              <h2
                id="mastery-heading"
                className="text-sm font-semibold text-foreground"
              >
                Mastery movement this week
              </h2>
            </div>
            <div className="mt-3 flex flex-wrap gap-2">
              <Badge variant="secondary">{masteryMovement.quizzed} quizzed</Badge>
              <Badge variant="success">{masteryMovement.mastered} mastered</Badge>
            </div>
            {masteryMovement.concepts.length === 0 ? (
              <p className="mt-4 text-xs text-foreground-muted">
                No concepts moved to quizzed or mastered from recorded quiz feedback this week yet.
              </p>
            ) : (
              <ul className="mt-4 space-y-2">
                {masteryMovement.concepts.map((concept) => (
                  <li
                    key={concept.conceptId}
                    className="flex flex-wrap items-center justify-between gap-2 rounded-xl border border-border-subtle bg-background-secondary px-3 py-2"
                  >
                    <span className="min-w-0 truncate text-sm text-foreground">
                      {concept.name}
                    </span>
                    <span className="flex items-center gap-2">
                      <span className="text-xs text-foreground-muted">
                        {Math.round(concept.confidenceScore * 100)}%
                      </span>
                      <Badge
                        variant={concept.masteryLevel === "mastered" ? "success" : "secondary"}
                      >
                        {concept.masteryLevel === "mastered" ? "Mastered" : "Quizzed"}
                      </Badge>
                    </span>
                  </li>
                ))}
              </ul>
            )}
          </Surface>

          <Surface
            variant="base"
            radius="card"
            className="p-4 sm:p-5"
            aria-labelledby="due-reviews-heading"
          >
            <div className="flex items-center gap-2">
              <CheckCircle2 className="size-4 text-primary" aria-hidden="true" />
              <h2
                id="due-reviews-heading"
                className="text-sm font-semibold text-foreground"
              >
                Due reviews
              </h2>
            </div>
            <dl className="mt-4 grid grid-cols-2 gap-3">
              <div className="rounded-xl border border-border-subtle bg-background-secondary p-3">
                <dt className="text-xs text-foreground-muted">Due now</dt>
                <dd className="mt-1 flex items-center gap-2 text-xl font-semibold text-foreground">
                  {dueReviews.due}
                  {dueReviews.due > 0 && (
                    <Badge variant="secondary">
                      <Award className="size-3" aria-hidden="true" />
                      ready
                    </Badge>
                  )}
                </dd>
              </div>
              <div className="rounded-xl border border-border-subtle bg-background-secondary p-3">
                <dt className="text-xs text-foreground-muted">Overdue</dt>
                <dd className="mt-1 text-xl font-semibold text-foreground">
                  {dueReviews.overdue}
                </dd>
              </div>
            </dl>
            <p className="mt-3 text-xs text-foreground-muted">
              Unreviewed workspace flashcards count as due from creation; scheduled cards count
              from their next due time. Overdue cards were due before today.
            </p>
          </Surface>
        </div>
      </div>
    </main>
  );
}
