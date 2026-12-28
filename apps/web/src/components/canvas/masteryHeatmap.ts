import type {
  ExplorationDepth,
  HeatTemperature,
  NodeHeatmapEntry,
  WorkspaceMasteryHeatmap,
} from "@graphmind/shared";
import type { CanvasItem } from "@/lib/canvas/types";

export const HEAT_TEMPERATURE_ORDER: HeatTemperature[] = [
  "cold",
  "cool",
  "warm",
  "hot",
];

export const HEAT_TEMPERATURE_LABELS: Record<HeatTemperature, string> = {
  cold: "Cold",
  cool: "Cool",
  warm: "Warm",
  hot: "Hot",
};

export const HEAT_TEMPERATURE_DESCRIPTIONS: Record<HeatTemperature, string> = {
  cold: "Unexplored",
  cool: "Familiar",
  warm: "Practiced",
  hot: "Mastered",
};

export const HEAT_CARD_CLASSES: Record<HeatTemperature, string> = {
  cold: "border-heat-cold bg-heat-cold-bg hover:bg-heat-cold-bg",
  cool: "border-heat-cool bg-heat-cool-bg hover:bg-heat-cool-bg",
  warm: "border-heat-warm bg-heat-warm-bg hover:bg-heat-warm-bg",
  hot: "border-heat-hot bg-heat-hot-bg hover:bg-heat-hot-bg",
};

export const HEAT_TEXT_CLASSES: Record<HeatTemperature, string> = {
  cold: "text-heat-cold",
  cool: "text-heat-cool",
  warm: "text-heat-warm",
  hot: "text-heat-hot",
};

export const HEAT_SWATCH_CLASSES: Record<HeatTemperature, string> = {
  cold: "border-heat-cold bg-heat-cold-bg text-heat-cold",
  cool: "border-heat-cool bg-heat-cool-bg text-heat-cool",
  warm: "border-heat-warm bg-heat-warm-bg text-heat-warm",
  hot: "border-heat-hot bg-heat-hot-bg text-heat-hot",
};

export const HEAT_SHAPE_CUES: Record<HeatTemperature, string> = {
  cold: "○",
  cool: "◔",
  warm: "◑",
  hot: "●",
};

export const DEPTH_LABELS: Record<ExplorationDepth, string> = {
  surface: "Surface",
  moderate: "Moderate",
  deep: "Deep",
  mastered: "Mastered",
};

export const DEPTH_DESCRIPTIONS: Record<ExplorationDepth, string> = {
  surface: "1–2 questions in this lineage",
  moderate: "3–5 questions or 1–2 branches",
  deep: "5+ questions, 3+ branches, or quiz completed",
  mastered: "Deep exploration plus spaced repetition passed",
};

const DEPTH_RANK: Record<ExplorationDepth, number> = {
  surface: 0,
  moderate: 1,
  deep: 2,
  mastered: 3,
};

/**
 * Resolve the persisted heatmap entry for a projected canvas item.
 * A segment can contain several message nodes; the strongest persisted
 * exploration signal across its lineage/thread wins.
 */
export function resolveHeatmapEntry(
  heatmap: WorkspaceMasteryHeatmap | null | undefined,
  item: CanvasItem,
): NodeHeatmapEntry | undefined {
  if (!heatmap?.nodes) return undefined;
  const candidateIds = new Set<string>([
    item.selectionId,
    ...item.itemIds,
    ...(item.threadId ? [item.threadId] : []),
  ]);
  const entries = Array.from(candidateIds)
    .map((id) => heatmap.nodes[id])
    .filter((entry): entry is NodeHeatmapEntry => Boolean(entry));
  if (entries.length === 0) return undefined;
  return entries.reduce((best, current) => {
    const bestDepth = DEPTH_RANK[best.depth] ?? 0;
    const currentDepth = DEPTH_RANK[current.depth] ?? 0;
    if (currentDepth !== bestDepth) return currentDepth > bestDepth ? current : best;
    return current.heatScore > best.heatScore ? current : best;
  });
}
