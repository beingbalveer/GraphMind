"use client";

import { Button } from "@/components/ui/button";
import { cn } from "@/lib/utils";
import { Check, ChevronDown, ChevronRight, Code2 } from "lucide-react";
import type { CanvasItem } from "@/lib/canvas/types";
import { ReviewBadge } from "@/components/reviews/ReviewBadge";

interface CanvasCardProps {
  item: CanvasItem;
  selected: boolean;
  streaming: boolean;
  onSelect: (id: string) => void;
  compact?: boolean;
  expanded?: boolean;
  completed?: boolean;
  reviewRequired?: boolean;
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
  reviewRequired = false,
}: CanvasCardProps) {
  const isChallenge = item.kind === "challenge";
  const accessibleLabel = isChallenge
    ? `Code challenge: ${item.summary || item.title}`.replace(/\s+/g, " ").trim()
    : item.title.replace(/\s+/g, " ").trim();
  return (
    <Button
      variant="ghost"
      aria-label={accessibleLabel}
      aria-pressed={selected}
      aria-description={item.summary}
      title={compact ? item.summary : undefined}
      aria-expanded={expanded}
      onClick={(event) => {
        event.stopPropagation();
        onSelect(item.selectionId);
      }}
      className={cn(
        "relative w-full min-w-0 flex-col whitespace-normal border",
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
      {reviewRequired && (
        <ReviewBadge className="absolute -left-2 -top-2 shadow-2xs" />
      )}
      {(!compact || item.metaLabel) && (
        <span
          className={cn(
            "canvas-card-meta flex w-full items-center text-2xs font-normal text-foreground-muted",
            compact ? "justify-center leading-3" : "mt-auto justify-between",
          )}
        >
          <span>
            {isChallenge
              ? `Code challenge${item.metaLabel ? ` · ${item.metaLabel}` : ""}`
              : item.kind === "conversation"
                ? `${item.itemIds.length} ${item.itemIds.length === 1 ? "message" : "messages"}`
                : (item.metaLabel ?? item.kind)}
          </span>
          {streaming && <span role="status">Writing…</span>}
        </span>
      )}
    </Button>
  );
}
