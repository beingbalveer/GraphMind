"use client";
import { useState } from "react";
import { CalendarDays, Lock } from "lucide-react";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { CurriculumGroup } from "./CurriculumGroup";
import type {
  DailyPlanData,
  LearningProfile,
  TopicProgressData,
} from "@/lib/roadmapTypes";

function statusLabel(status: TopicProgressData["status"]) {
  if (status === "completed") return "Completed";
  if (status === "in_progress") return "In progress";
  return "Not started";
}

function statusVariant(status: TopicProgressData["status"]) {
  if (status === "completed") return "success" as const;
  if (status === "in_progress") return "info" as const;
  return "secondary" as const;
}

export function DailyPlanPanel({
  profile,
  plan,
  loading,
  error,
  catchUpError,
  catchingUp,
  canWrite = false,
  progress,
  onOpenTopic,
  onRetry,
  onCatchUp,
}: {
  workspaceId: string;
  profile: LearningProfile;
  plan: DailyPlanData | null;
  loading: boolean;
  error: string | null;
  catchUpError: string | null;
  catchingUp: boolean;
  canWrite?: boolean;
  progress?: Record<string, TopicProgressData>;
  onOpenTopic?: (id: string) => void;
  onRetry: () => void;
  onCatchUp: () => void;
}) {
  const [expanded, setExpanded] = useState(false);
  if (!profile.targetDate || !profile.dailyMinutes) return null;
  return (
    <section
      aria-labelledby="daily-plan-heading"
      className="space-y-4 rounded-2xl border border-border bg-surface p-4"
    >
      <div className="flex flex-wrap items-start justify-between gap-3">
        <div className="space-y-1">
          <h2
            id="daily-plan-heading"
            className="flex items-center gap-2 text-base font-medium text-foreground"
          >
            <CalendarDays className="size-4 text-foreground-muted" />
            Daily plan
          </h2>
          <p className="text-xs text-foreground-muted">
            Target {profile.targetDate} · {profile.dailyMinutes} minutes/day
          </p>
        </div>
        {plan && (
          <div className="flex flex-wrap items-center gap-2">
            <Badge variant="outline">
              Day {plan.effectiveDay} of {plan.totalDays}
            </Badge>
            {plan.fullyUnlocked && <Badge variant="success">All days unlocked</Badge>}
          </div>
        )}
      </div>

      {loading && !plan && (
        <p role="status" className="text-sm text-foreground-muted">
          Loading daily plan…
        </p>
      )}

      {error && (
        <div className="space-y-2">
          <p role="alert" className="text-sm text-destructive">
            {error}
          </p>
          <Button variant="secondary" size="sm" onClick={onRetry}>
            Retry
          </Button>
        </div>
      )}

      {plan && (
        <>
          <div className="space-y-3">
            <div className="flex flex-wrap items-center justify-between gap-2">
              <h3 className="text-sm font-medium text-foreground">Today’s lessons</h3>
              <Button
                variant="outline"
                size="sm"
                disabled={!canWrite || catchingUp || !plan.canCatchUp}
                onClick={onCatchUp}
              >
                {catchingUp
                  ? "Catching up…"
                  : plan.canCatchUp
                    ? "Catch up one day"
                    : "All days unlocked"}
              </Button>
            </div>
            {catchUpError && (
              <p role="alert" className="text-xs text-destructive">
                {catchUpError}
              </p>
            )}
            {plan.todayLessons.length === 0 ? (
              <p className="text-sm text-foreground-muted">
                No lessons are unlocked yet. Use catch-up to unlock the next day.
              </p>
            ) : (
              <ul className="space-y-2">
                {plan.todayLessons.map((lesson) => {
                  const status = progress?.[lesson.topicId]?.status ?? lesson.status;
                  return (
                    <li
                      key={lesson.topicId}
                      className="flex flex-wrap items-center justify-between gap-2 rounded-xl border border-border-subtle bg-background px-3 py-2"
                    >
                      <div className="min-w-0 space-y-1">
                        <p className="text-sm text-foreground">{lesson.title}</p>
                        <p className="text-xs text-foreground-muted">
                          Day {lesson.day} · {lesson.date} · {lesson.minutes} min
                        </p>
                      </div>
                      <div className="flex flex-wrap items-center gap-2">
                        {lesson.overdue && status !== "completed" && (
                          <Badge variant="warning">Overdue</Badge>
                        )}
                        <Badge variant={statusVariant(status)}>
                          {statusLabel(status)}
                        </Badge>
                        {onOpenTopic && (
                          <Button
                            variant="ghost"
                            size="sm"
                            aria-label={`Open ${lesson.title}`}
                            onClick={() => onOpenTopic(lesson.topicId)}
                          >
                            Open
                          </Button>
                        )}
                      </div>
                    </li>
                  );
                })}
              </ul>
            )}
          </div>

          <CurriculumGroup
            id="full-daily-schedule"
            title="Full schedule"
            open={expanded}
            onToggle={() => setExpanded((value) => !value)}
          >
            <div className="space-y-3">
              {plan.days.map((day) => (
                <section key={day.day} className="space-y-1">
                  <div className="flex flex-wrap items-center gap-2">
                    <h4 className="text-xs font-medium text-foreground">
                      Day {day.day} · {day.date} · {day.minutes} min
                    </h4>
                    {day.locked ? (
                      <Badge variant="secondary">
                        <Lock className="mr-1 size-3" />
                        Locked
                      </Badge>
                    ) : (
                      <Badge variant="outline">Unlocked</Badge>
                    )}
                  </div>
                  <div className="space-y-1">
                    {day.entries.map((entry) => {
                      const status = progress?.[entry.topicId]?.status ?? entry.status;
                      const locked = day.locked || !entry.unlocked;
                      return (
                        <div
                          key={`${entry.topicId}-${entry.sequence}`}
                          className={`flex flex-wrap items-center justify-between gap-2 rounded-lg px-2 py-1 text-xs ${
                            locked
                              ? "text-foreground-muted"
                              : "text-foreground"
                          }`}
                        >
                          <span className="min-w-0 flex-1">
                            {entry.title}
                            {entry.sequence > 0 ? ` · part ${entry.sequence + 1}` : ""}
                          </span>
                          <span className="text-foreground-muted">
                            {entry.minutes} min
                          </span>
                          {locked ? (
                            <span className="text-foreground-subtle">
                              Unlocks {day.date}
                            </span>
                          ) : (
                            <Badge variant={statusVariant(status)}>
                              {statusLabel(status)}
                            </Badge>
                          )}
                        </div>
                      );
                    })}
                  </div>
                </section>
              ))}
            </div>
          </CurriculumGroup>
        </>
      )}
    </section>
  );
}
