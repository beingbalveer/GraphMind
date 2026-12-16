"use client";

import { useState } from "react";
import Link from "next/link";
import { Award, CalendarDays, RefreshCw, Target } from "lucide-react";
import { Badge } from "@/components/ui/badge";
import { Button, buttonVariants } from "@/components/ui/button";
import { useChallenges } from "@/hooks/useChallenges";
import type {
  ChallengeWindowStatus,
  WeeklyChallengeView,
} from "@/lib/challengesApi";
import { buildWorkspaceUrl } from "@/lib/urls";
import { cn } from "@/lib/utils";

export interface WeeklyChallengesPanelProps {
  workspaceId?: string | null;
  className?: string;
}

const WINDOW_BADGE: Record<
  ChallengeWindowStatus,
  { label: string; variant: "success" | "info" | "secondary" }
> = {
  active: { label: "Active", variant: "success" },
  upcoming: { label: "Upcoming", variant: "info" },
  ended: { label: "Ended", variant: "secondary" },
};

function formatWhen(value: string): string {
  const date = new Date(value);
  if (Number.isNaN(date.getTime())) return "";
  return date.toLocaleDateString(undefined, {
    month: "short",
    day: "numeric",
    year: "numeric",
  });
}

function ChallengeCard({
  challenge,
  joining,
  onJoin,
}: {
  challenge: WeeklyChallengeView;
  joining: boolean;
  onJoin: (challengeId: string) => void;
}) {
  const percent = Math.min(
    100,
    Math.round((challenge.completedCount / challenge.targetCompletions) * 100),
  );
  const completed = challenge.completedAt !== null || challenge.badge !== null;
  const window = WINDOW_BADGE[challenge.windowStatus];

  return (
    <article
      data-testid={`weekly-challenge-${challenge.id}`}
      className="space-y-4 rounded-2xl border border-border-subtle bg-surface p-5"
    >
      <div className="flex flex-wrap items-start justify-between gap-3">
        <div className="min-w-0">
          <h3 className="text-base font-medium text-foreground">
            {challenge.title}
          </h3>
          {challenge.summary && (
            <p className="mt-1 text-sm text-foreground-muted">
              {challenge.summary}
            </p>
          )}
        </div>
        <div className="flex shrink-0 flex-wrap items-center gap-1.5">
          <Badge variant={window.variant}>{window.label}</Badge>
          {challenge.joined && <Badge variant="outline">Joined</Badge>}
        </div>
      </div>

      <div className="flex flex-wrap items-center gap-x-4 gap-y-2 text-xs text-foreground-muted">
        <span className="inline-flex items-center gap-1.5">
          <Target className="size-3.5" />
          Complete {challenge.targetCompletions}{" "}
          {challenge.targetCompletions === 1 ? "topic" : "topics"} to earn a badge
        </span>
        <span className="inline-flex items-center gap-1.5">
          <CalendarDays className="size-3.5" />
          Ends {formatWhen(challenge.endsAt)}
        </span>
      </div>

      {challenge.joined ? (
        <div className="space-y-3">
          <div
            role="progressbar"
            aria-label={`Challenge progress: ${challenge.title}`}
            aria-valuemin={0}
            aria-valuemax={challenge.targetCompletions}
            aria-valuenow={Math.min(
              challenge.completedCount,
              challenge.targetCompletions,
            )}
            className="h-2 w-full overflow-hidden rounded-full bg-muted"
          >
            <div
              className="h-full rounded-full bg-primary transition-all motion-reduce:transition-none"
              style={{ width: `${percent}%` }}
            />
          </div>
          <p
            data-testid="challenge-progress-text"
            className="text-sm text-foreground-muted"
          >
            {challenge.completedCount} of {challenge.targetCompletions} topics
            completed
          </p>
          {completed && (
            <div
              data-testid="challenge-completed"
              className="flex flex-wrap items-center gap-2 text-sm font-medium text-success"
            >
              <Award className="size-4" />
              Challenge completed
            </div>
          )}
          {challenge.badge && (
            <div
              data-testid="challenge-badge"
              className="flex flex-wrap items-center gap-2 rounded-xl border border-success bg-success-bg px-3 py-2 text-sm text-success"
            >
              <Award className="size-4" />
              <span className="font-medium">{challenge.badge.label}</span>
              <span className="text-xs">
                Earned {formatWhen(challenge.badge.earnedAt)}
              </span>
            </div>
          )}
          {challenge.workspaceId && (
            <div>
              <Link
                href={buildWorkspaceUrl(challenge.workspaceId)}
                className={buttonVariants({ variant: "outline", size: "sm" })}
              >
                Open challenge roadmap
              </Link>
            </div>
          )}
        </div>
      ) : (
        <div>
          <Button
            size="sm"
            loading={joining}
            loadingLabel="Joining challenge"
            disabled={challenge.windowStatus === "ended"}
            onClick={() => onJoin(challenge.id)}
          >
            {challenge.windowStatus === "ended"
              ? "Challenge ended"
              : "Join challenge"}
          </Button>
        </div>
      )}
    </article>
  );
}

/** Weekly learning challenges: join, progress, completion, and persisted badges (§8.3). */
export function WeeklyChallengesPanel({
  workspaceId,
  className,
}: WeeklyChallengesPanelProps) {
  const challenges = useChallenges(workspaceId);
  const [feedback, setFeedback] = useState<string | null>(null);

  const handleJoin = async (challengeId: string) => {
    setFeedback(null);
    const updated = await challenges.join(challengeId);
    if (updated) setFeedback(`Joined ${updated.title}.`);
  };

  const initialLoading = challenges.isLoading && challenges.items.length === 0;

  return (
    <div
      data-testid="weekly-challenges-panel"
      className={cn("max-w-2xl space-y-6", className)}
    >
      {!workspaceId ? (
        <section className="space-y-1">
          <h2 className="text-sm font-medium text-foreground">
            Weekly learning challenges
          </h2>
          <p className="text-sm text-foreground-muted">
            Open a workspace to join weekly learning challenges.
          </p>
        </section>
      ) : initialLoading ? (
        <p role="status" className="text-sm text-foreground-muted">
          Loading weekly challenges…
        </p>
      ) : challenges.error ? (
        <div
          data-testid="weekly-challenges-error"
          role="alert"
          className="flex items-start justify-between gap-4 rounded-xl border border-destructive/30 bg-destructive/10 p-4"
        >
          <p className="text-sm text-destructive">{challenges.error}</p>
          <Button size="sm" variant="outline" onClick={challenges.refresh}>
            <RefreshCw className="size-3.5" />
            Retry
          </Button>
        </div>
      ) : (
        <>
          <section className="flex flex-wrap items-start justify-between gap-3">
            <div>
              <h2 className="text-sm font-medium text-foreground">
                Weekly learning challenges
              </h2>
              <p className="mt-1 text-sm text-foreground-muted">
                Join a platform-wide challenge, finish the target topics in its
                starter roadmap, and earn a badge that stays on your account.
              </p>
            </div>
            <Button
              size="sm"
              variant="outline"
              loading={challenges.isLoading && challenges.items.length > 0}
              loadingLabel="Refreshing challenge progress"
              onClick={challenges.refresh}
            >
              <RefreshCw className="size-3.5" />
              Refresh progress
            </Button>
          </section>

          {challenges.items.length === 0 ? (
            <p
              data-testid="weekly-challenges-empty"
              className="rounded-xl border border-border-subtle bg-surface p-4 text-sm text-foreground-muted"
            >
              No weekly challenges are scheduled yet. Check back soon.
            </p>
          ) : (
            <div className="space-y-4">
              {challenges.items.map((challenge) => (
                <ChallengeCard
                  key={challenge.id}
                  challenge={challenge}
                  joining={challenges.joiningId === challenge.id}
                  onJoin={(id) => void handleJoin(id)}
                />
              ))}
            </div>
          )}
        </>
      )}

      {challenges.actionError && (
        <p role="alert" className="text-sm text-destructive">
          {challenges.actionError}
        </p>
      )}
      <p role="status" aria-live="polite" className="text-xs text-success">
        {feedback}
      </p>
    </div>
  );
}
