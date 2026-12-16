"use client";
import { Check, ArrowUpRight, Lock } from "lucide-react";
import { Button } from "@/components/ui/button";
import { cn } from "@/lib/utils";
import type {
  CurriculumItemData,
  TopicGateState,
  TopicProgressData,
} from "@/lib/roadmapTypes";
import { ReviewBadge } from "@/components/reviews/ReviewBadge";
export function TopicRow({
  topic,
  progress,
  gate,
  onOpen,
  effortMinutes = topic.estimateMinutes,
  sessionSequence,
  atRisk = false,
  locked: deadlineLocked = false,
  unlockDate,
}: {
  topic: CurriculumItemData;
  progress?: TopicProgressData;
  gate?: TopicGateState;
  onOpen?: (id: string) => void;
  effortMinutes?: number | null;
  sessionSequence?: number;
  atRisk?: boolean;
  locked?: boolean;
  unlockDate?: string | null;
}) {
  const gateLocked = Boolean(gate?.locked);
  const isLocked = deadlineLocked || gateLocked;
  const missingTitles = gate?.missingPrerequisites.map((item) => item.title) ?? [];
  const missingLabel = missingTitles.join(", ");
  const content = (
    <>
      <span
        className="flex size-4 shrink-0 items-center justify-center rounded-full border border-border text-foreground-muted"
        aria-label={
          isLocked
            ? "Locked"
            : progress?.status === "completed"
              ? "Completed"
              : "Not completed"
        }
      >
        {isLocked ? (
          <Lock className="size-3" />
        ) : (
          progress?.status === "completed" && <Check className="size-3" />
        )}
      </span>
      <span
        className={`reading-text min-w-0 flex-1 ${
          isLocked ? "text-foreground-muted" : "text-reading-foreground"
        }`}
      >
        {topic.title}
      </span>
      {atRisk && <ReviewBadge className="shrink-0" />}
      {gateLocked && (
        <span
          className="flex shrink-0 items-center gap-1 text-xs font-normal text-foreground-muted"
          title={
            missingLabel ? `Locked until ${missingLabel} is completed` : "Locked"
          }
        >
          <Lock aria-hidden="true" className="size-3" />
          <span>
            Locked{missingLabel ? ` · ${missingLabel}` : ""}
          </span>
        </span>
      )}
      <span className="shrink-0 text-xs font-normal text-foreground-subtle">
        {deadlineLocked
          ? unlockDate
            ? `Locked · Unlocks ${unlockDate}`
            : "Locked"
          : `${effortMinutes ? `${effortMinutes} min` : "Self paced"}${
              sessionSequence !== undefined
                ? ` · Session ${sessionSequence + 1}`
                : ""
            }${
              progress?.status === "in_progress" ? " · In progress" : ""
            }`}
      </span>
      {!deadlineLocked && onOpen && (
        <ArrowUpRight className="size-3 shrink-0 text-foreground-muted" />
      )}
    </>
  );
  const className = cn(
    "flex h-auto w-full items-center justify-start gap-3 whitespace-normal rounded-none border-b border-border-subtle px-1 py-3 text-left last:border-b-0",
    "transition-[opacity,background-color] duration-300 ease-out motion-reduce:transition-none",
    isLocked && "opacity-60",
  );
  const label = gateLocked
    ? `Open ${topic.title}, locked${
        missingLabel ? ` until ${missingLabel} completed` : ""
      }`
    : `Open ${topic.title}`;
  return onOpen && !deadlineLocked ? (
    <Button
      variant="ghost"
      className={className}
      aria-label={label}
      onClick={() => onOpen(topic.id)}
    >
      {content}
    </Button>
  ) : (
    <div
      className={className}
      aria-disabled={isLocked || undefined}
      aria-label={
        isLocked
          ? `${topic.title} locked${
              deadlineLocked && unlockDate
                ? ` until ${unlockDate}`
                : gateLocked && missingLabel
                  ? ` until ${missingLabel} completed`
                  : ""
            }`
          : undefined
      }
    >
      {content}
    </div>
  );
}
