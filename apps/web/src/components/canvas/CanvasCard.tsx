"use client";

import { Button } from "@/components/ui/button";
import { AnnotationIndicator } from "@/components/annotations/AnnotationIndicator";
import { cn } from "@/lib/utils";
import type { NodeAnnotation } from "@/lib/annotationApi";
import {
  Check,
  ChevronDown,
  ChevronRight,
  Circle,
  Code2,
  Layers,
  Microscope,
  Trophy,
  type LucideIcon,
} from "lucide-react";
import type { CanvasItem } from "@/lib/canvas/types";
import type { ExplorationDepth, NodeHeatmapEntry } from "@graphmind/shared";
import {
  DEPTH_LABELS,
  HEAT_CARD_CLASSES,
  HEAT_TEXT_CLASSES,
} from "./masteryHeatmap";

const DEPTH_ICONS: Record<ExplorationDepth, LucideIcon> = {
  surface: Circle,
  moderate: Layers,
  deep: Microscope,
  mastered: Trophy,
};

type CardHeatInfo = Pick<
  NodeHeatmapEntry,
  "temperature" | "depth" | "heatRationale" | "depthSignals"
>;

interface CanvasCardProps {
  item: CanvasItem;
  selected: boolean;
  streaming: boolean;
  onSelect: (id: string) => void;
  compact?: boolean;
  expanded?: boolean;
  completed?: boolean;
  annotations?: NodeAnnotation[];
  dimmed?: boolean;
  heat?: CardHeatInfo;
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
  annotations,
  dimmed = false,
  heat,
}: CanvasCardProps) {
  const depthLabel = heat ? DEPTH_LABELS[heat.depth] : undefined;
  const DepthIcon = heat ? DEPTH_ICONS[heat.depth] : undefined;
  const heatDescription = heat
    ? `Exploration depth: ${depthLabel}. ${heat.heatRationale}`
    : undefined;
  const isChallenge = item.kind === "challenge";
  const accessibleLabel = isChallenge
    ? `Code challenge: ${item.summary || item.title}`.replace(/\s+/g, " ").trim()
    : item.title.replace(/\s+/g, " ").trim();
  return (
    <Button
      variant="ghost"
      aria-label={accessibleLabel}
      aria-pressed={selected}
      aria-description={
        heatDescription
          ? [item.summary, heatDescription].filter(Boolean).join(" ")
          : item.summary
      }
      title={
        heatDescription
          ? heatDescription
          : compact
            ? item.summary
            : undefined
      }
      aria-expanded={expanded}
      data-canvas-node-card={item.id}
      data-dimmed={dimmed ? "true" : undefined}
      data-heat-temperature={heat?.temperature}
      data-exploration-depth={heat?.depth}
      onClick={(event) => {
        event.stopPropagation();
        onSelect(item.selectionId);
      }}
      className={cn(
        "w-full min-w-0 flex-col whitespace-normal border",
        compact
          ? "h-16 items-center justify-center gap-1 rounded-lg p-2 text-center"
          : "h-32 items-start justify-start gap-2 rounded-xl p-3 text-left shadow-2xs",
        isChallenge
          ? "bg-challenge-bg"
          : item.lane === "spine"
            ? "bg-canvas-milestone"
            : "bg-canvas-topic",
        heat && HEAT_CARD_CLASSES[heat.temperature],
        heat ? "transition-colors motion-reduce:transition-none" : null,
        selected
          ? "border-foreground"
          : heat
            ? null
            : isChallenge
              ? "border-challenge-border"
              : "border-border",
        dimmed && "opacity-40",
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
        {annotations && annotations.length > 0 && (
          <AnnotationIndicator annotations={annotations} className="shrink-0" />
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
      {(!compact || item.metaLabel || heat) && (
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
          {heat && DepthIcon && depthLabel && (
            <span
              data-testid="depth-indicator"
              data-depth={heat.depth}
              data-temperature={heat.temperature}
              className={cn(
                "inline-flex min-w-0 items-center gap-1 font-medium",
                HEAT_TEXT_CLASSES[heat.temperature],
              )}
            >
              <DepthIcon aria-hidden className="size-3 shrink-0" />
              <span className="truncate">{depthLabel}</span>
              <span className="sr-only">
                {heat.heatRationale}. {heat.depthSignals.join(", ")}
              </span>
            </span>
          )}
          {streaming && <span role="status">Writing…</span>}
        </span>
      )}
    </Button>
  );
}
