"use client";

import { Button } from "@/components/ui/button";
import { cn } from "@/lib/utils";
import { Check, ChevronDown, ChevronRight, Code2, Lock } from "lucide-react";
import type { CanvasItem } from "@/lib/canvas/types";

interface CanvasCardProps {
  item: CanvasItem;
  selected: boolean;
  streaming: boolean;
  onSelect: (id: string) => void;
  compact?: boolean;
  expanded?: boolean;
  completed?: boolean;
  locked?: boolean;
  lockedLabel?: string;
}

/** One accessible selection surface shared by conversation and curriculum nodes. */
export function CanvasCard({
  item,
  selected,
  streaming,
  onSelect,
  compact = false,
  expanded,
  completed,
  locked = false,
  lockedLabel,
}: CanvasCardProps) {
  const normalizedTitle = item.title.replace(/\s+/g, " ").trim();
  const isChallenge = item.kind === "challenge";
  const baseLabel = isChallenge
    ? `Code challenge: ${item.summary || item.title}`.replace(/\s+/g, " ").trim()
    : normalizedTitle;
  const lockDescription = locked
    ? (lockedLabel ?? "Locked. Complete prerequisites first.")
    : undefined;
  return (
    <Button
      variant="ghost"
      aria-label={locked ? `${baseLabel} — ${lockDescription}` : baseLabel}
      aria-pressed={selected}
      aria-description={
        locked && item.summary
          ? `${item.summary} ${lockDescription}`
          : (lockDescription ?? item.summary)
      }
      title={
        compact
          ? locked && item.summary
            ? `${item.summary} — ${lockDescription}`
            : (item.summary ?? lockDescription)
          : undefined
      }
      aria-expanded={expanded}
      data-locked={locked ? "true" : undefined}
      onClick={(event) => {
        event.stopPropagation();
        onSelect(item.selectionId);
      }}
      className={cn(
        "w-full min-w-0 flex-col whitespace-normal border",
        "transition-[opacity,background-color] duration-300 ease-out motion-reduce:transition-none",
        compact
          ? "h-16 items-center justify-center gap-1 rounded-lg p-2 text-center"
          : "h-32 items-start justify-start gap-2 rounded-xl p-3 text-left shadow-2xs",
        isChallenge
          ? "bg-challenge-bg"
          : item.lane === "spine"
            ? "bg-canvas-milestone"
            : "bg-canvas-topic",
        selected
          ? "border-foreground"
          : isChallenge
            ? "border-challenge-border"
            : "border-border",
        locked && "opacity-60",
      )}
    >
      <span className="flex w-full items-center justify-center gap-1">
        {isChallenge && <Code2 aria-hidden="true" className="size-3.5 shrink-0 text-challenge" />}
        <span
          className={cn(
            "line-clamp-2 break-words text-sm font-medium text-foreground",
            compact ? "leading-4" : "w-full leading-5",
          )}
        >
          {item.title}
        </span>
        {locked && (
          <Lock
            aria-hidden="true"
            className="size-3 shrink-0 text-foreground-muted"
          />
        )}
        {completed && (
          <Check aria-hidden className="size-3 shrink-0 text-success" />
        )}
        {compact &&
          expanded !== undefined &&
          (expanded ? (
            <ChevronDown aria-hidden className="size-3 shrink-0" />
          ) : (
            <ChevronRight aria-hidden className="size-3 shrink-0" />
          ))}
      </span>
      {!compact && item.summary && (
        <span className="canvas-card-summary line-clamp-2 w-full break-words text-xs font-normal leading-4 text-foreground-muted">
          {item.summary}
        </span>
      )}
      {(!compact || item.metaLabel || locked) && (
        <span
          className={cn(
            "canvas-card-meta flex w-full items-center text-2xs font-normal text-foreground-muted",
            compact ? "justify-center leading-3" : "mt-auto justify-between",
          )}
        >
          <span>
            {locked ? (
              <>
                Locked
                {item.metaLabel ? ` · ${item.metaLabel}` : ""}
              </>
            ) : isChallenge ? (
              `Code challenge${item.metaLabel ? ` · ${item.metaLabel}` : ""}`
            ) : item.kind === "conversation" ? (
              `${item.itemIds.length} ${item.itemIds.length === 1 ? "message" : "messages"}`
            ) : (
              (item.metaLabel ?? item.kind)
            )}
          </span>
          {streaming && <span role="status">Writing…</span>}
        </span>
      )}
    </Button>
  );
}
