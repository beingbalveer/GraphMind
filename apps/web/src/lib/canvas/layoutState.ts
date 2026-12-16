import type { CanvasBounds, CanvasLayout, CanvasPoint } from "./types";

const GRID_CELL = 512;
const OVERLAP_GAP = 16;

function cellsForRect(
  left: number,
  top: number,
  right: number,
  bottom: number,
): string[] {
  const minX = Math.floor(left / GRID_CELL);
  const maxX = Math.floor(right / GRID_CELL);
  const minY = Math.floor(top / GRID_CELL);
  const maxY = Math.floor(bottom / GRID_CELL);
  const keys: string[] = [];
  for (let x = minX; x <= maxX; x += 1) {
    for (let y = minY; y <= maxY; y += 1) {
      keys.push(`${x}:${y}`);
    }
  }
  return keys;
}

/**
 * Preserve manual placement, and find room for only newly introduced cards.
 *
 * Uses a spatial hash grid so reconciliation stays near-linear for 10k+ node
 * layouts instead of scanning every existing card for every new card.
 */
export function reconcilePositions(
  current: CanvasLayout,
  generated: CanvasLayout,
  bounds: Record<string, CanvasBounds> = {},
): CanvasLayout {
  // Visibility changes (collapsed phases and timeline replay) are not deletions.
  // Retain hidden placement so expanding the same concept restores its position.
  const positions: Record<string, CanvasPoint> = { ...current.positions };
  const generatedIds = new Set(Object.keys(generated.positions));
  const size = (id: string) => bounds[id] ?? { width: 300, height: 128 };
  for (const id of generatedIds) {
    if (current.positions[id]) positions[id] = current.positions[id];
  }

  // Index already-placed cards that belong to the new topology.
  const grid = new Map<string, string[]>();
  const order = new Map<string, number>();
  const insert = (id: string, point: CanvasPoint) => {
    const box = size(id);
    for (const key of cellsForRect(
      point.x,
      point.y,
      point.x + box.width + OVERLAP_GAP,
      point.y + box.height + OVERLAP_GAP,
    )) {
      const bucket = grid.get(key);
      if (bucket) bucket.push(id);
      else grid.set(key, [id]);
    }
  };
  let index = 0;
  for (const [id, point] of Object.entries(positions)) {
    if (!generatedIds.has(id)) continue;
    order.set(id, index++);
    insert(id, point);
  }

  const overlaps = (
    candidate: CanvasPoint,
    id: string,
    other: string,
    otherPoint: CanvasPoint,
  ): boolean => {
    const otherSize = size(other);
    const ownSize = size(id);
    return (
      candidate.x < otherPoint.x + otherSize.width + OVERLAP_GAP &&
      candidate.x + ownSize.width + OVERLAP_GAP > otherPoint.x &&
      candidate.y < otherPoint.y + otherSize.height + OVERLAP_GAP &&
      candidate.y + ownSize.height + OVERLAP_GAP > otherPoint.y
    );
  };

  const findOverlap = (
    point: CanvasPoint,
    id: string,
  ): [string, CanvasPoint] | undefined => {
    const ownSize = size(id);
    const candidateIds = new Set<string>();
    for (const key of cellsForRect(
      point.x,
      point.y,
      point.x + ownSize.width + OVERLAP_GAP,
      point.y + ownSize.height + OVERLAP_GAP,
    )) {
      const bucket = grid.get(key);
      if (bucket) for (const other of bucket) candidateIds.add(other);
    }
    const ordered = Array.from(candidateIds).sort(
      (a, b) => (order.get(a) ?? 0) - (order.get(b) ?? 0),
    );
    for (const other of ordered) {
      const otherPoint = positions[other];
      if (!otherPoint) continue;
      if (overlaps(point, id, other, otherPoint)) return [other, otherPoint];
    }
    return undefined;
  };

  for (const [id, initial] of Object.entries(generated.positions)) {
    if (positions[id]) continue;
    const point = { ...initial };
    let overlapping: [string, CanvasPoint] | undefined;
    do {
      overlapping = findOverlap(point, id);
      if (overlapping)
        point.y = overlapping[1].y + size(overlapping[0]).height + OVERLAP_GAP;
    } while (overlapping);
    positions[id] = point;
    order.set(id, index++);
    insert(id, point);
  }
  return {
    ...generated,
    viewport: current.viewport,
    positions,
    collapsedNodeIds: current.collapsedNodeIds ?? [],
    focusMode: current.focusMode ?? false,
    focusNodeId: current.focusNodeId ?? null,
  };
}
