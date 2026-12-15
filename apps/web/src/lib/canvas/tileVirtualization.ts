import type {
  CanvasBounds,
  CanvasGraph,
  CanvasItem,
  CanvasLink,
  CanvasPoint,
} from "./types";

/**
 * Pure, deterministic tile index for large canvases.
 *
 * World coordinates are chunked into square tiles. Only tiles intersecting the
 * viewport (plus a one-tile overscan ring) are queried, so a 10k+ node graph can
 * stay responsive without changing layout, selection, or persistence data.
 */
export interface ViewportTransform {
  x: number;
  y: number;
  zoom: number;
}

export interface ViewportSize {
  width: number;
  height: number;
}

export interface WorldBounds {
  left: number;
  top: number;
  right: number;
  bottom: number;
}

export interface TileIndexOptions {
  tileSize?: number;
  overscan?: number;
  sizeFor?: (item: CanvasItem) => CanvasBounds;
}

export interface TileIndex {
  tileSize: number;
  overscan: number;
  graphBounds: WorldBounds;
  positions: Record<string, CanvasPoint>;
  sizes: Record<string, CanvasBounds>;
  tiles: Map<string, string[]>;
  linksByItem: Map<string, CanvasLink[]>;
  itemById: Map<string, CanvasItem>;
  linkCount: number;
}

export interface VisibleGraph {
  itemIds: string[];
  itemSet: Set<string>;
  links: CanvasLink[];
  tileKeys: string[];
  totalItems: number;
  totalLinks: number;
}

export const DEFAULT_TILE_SIZE = 512;
export const DEFAULT_OVERSCAN = 1;
export const DEFAULT_FALLBACK_ITEM_SIZE: CanvasBounds = { width: 300, height: 128 };

export function defaultItemSize(item: CanvasItem, layoutMode: "spine" | "roadmap" = "spine"): CanvasBounds {
  if (layoutMode === "roadmap") return { width: item.lane === "spine" ? 220 : 240, height: 64 };
  return { width: item.lane === "spine" ? 260 : 300, height: 128 };
}

/** Convert a React Flow viewport ({x,y,zoom}) and container size to world bounds. */
export function viewportToWorldBounds(
  viewport: ViewportTransform,
  viewportSize: ViewportSize,
): WorldBounds {
  const zoom = Number.isFinite(viewport.zoom) && viewport.zoom > 0 ? viewport.zoom : 1;
  const left = -viewport.x / zoom + 0;
  const top = -viewport.y / zoom + 0;
  const right = (viewportSize.width - viewport.x) / zoom + 0;
  const bottom = (viewportSize.height - viewport.y) / zoom + 0;
  return {
    left: Math.min(left, right),
    top: Math.min(top, bottom),
    right: Math.max(left, right),
    bottom: Math.max(top, bottom),
  };
}

export function tileKey(tx: number, ty: number): string {
  return `${tx}:${ty}`;
}

export function tilesForBounds(
  bounds: WorldBounds,
  tileSize: number,
  overscan = 0,
): { minX: number; maxX: number; minY: number; maxY: number } {
  const size = tileSize > 0 ? tileSize : DEFAULT_TILE_SIZE;
  const expand = Math.max(0, Math.floor(overscan));
  const minX = Math.floor(bounds.left / size) - expand;
  const maxX = Math.floor(bounds.right / size) + expand;
  const minY = Math.floor(bounds.top / size) - expand;
  const maxY = Math.floor(bounds.bottom / size) + expand;
  return { minX, maxX, minY, maxY };
}

export function boundsForRect(point: CanvasPoint, size: CanvasBounds): WorldBounds {
  return {
    left: point.x,
    top: point.y,
    right: point.x + Math.max(1, size.width),
    bottom: point.y + Math.max(1, size.height),
  };
}

export function unionBounds(bounds: WorldBounds[]): WorldBounds {
  if (!bounds.length) return { left: 0, top: 0, right: 0, bottom: 0 };
  let left = Infinity;
  let top = Infinity;
  let right = -Infinity;
  let bottom = -Infinity;
  for (const box of bounds) {
    if (box.left < left) left = box.left;
    if (box.top < top) top = box.top;
    if (box.right > right) right = box.right;
    if (box.bottom > bottom) bottom = box.bottom;
  }
  return { left, top, right, bottom };
}

/** Build a spatial tile index over all graph items and their layout positions. */
export function buildTileIndex(
  graph: CanvasGraph,
  positions: Record<string, CanvasPoint>,
  options: TileIndexOptions = {},
): TileIndex {
  const tileSize = options.tileSize && options.tileSize > 0 ? options.tileSize : DEFAULT_TILE_SIZE;
  const overscan = options.overscan ?? DEFAULT_OVERSCAN;
  const fallbackSize = options.sizeFor ?? ((item: CanvasItem) => defaultItemSize(item));
  const tiles = new Map<string, string[]>();
  const sizes: Record<string, CanvasBounds> = {};
  const itemById = new Map<string, CanvasItem>();
  const linksByItem = new Map<string, CanvasLink[]>();
  const resolvedPositions: Record<string, CanvasPoint> = {};
  const itemBoxes: WorldBounds[] = [];

  for (const item of graph.items) {
    itemById.set(item.id, item);
    const position = positions[item.id] ?? { x: 40, y: 40 };
    resolvedPositions[item.id] = position;
    const measured = fallbackSize(item);
    const size = {
      width: measured.width > 0 ? measured.width : DEFAULT_FALLBACK_ITEM_SIZE.width,
      height: measured.height > 0 ? measured.height : DEFAULT_FALLBACK_ITEM_SIZE.height,
    };
    sizes[item.id] = size;
    const box = boundsForRect(position, size);
    itemBoxes.push(box);
    const range = tilesForBounds(box, tileSize, 0);
    for (let tx = range.minX; tx <= range.maxX; tx += 1) {
      for (let ty = range.minY; ty <= range.maxY; ty += 1) {
        const key = tileKey(tx, ty);
        const bucket = tiles.get(key);
        if (bucket) bucket.push(item.id);
        else tiles.set(key, [item.id]);
      }
    }
  }

  for (const link of graph.links) {
    for (const id of [link.source, link.target]) {
      const bucket = linksByItem.get(id);
      if (bucket) bucket.push(link);
      else linksByItem.set(id, [link]);
    }
  }

  return {
    tileSize,
    overscan,
    graphBounds: unionBounds(itemBoxes),
    positions: resolvedPositions,
    sizes,
    tiles,
    linksByItem,
    itemById,
    linkCount: graph.links.length,
  };
}

/** Tile keys covering the viewport plus the configured overscan ring. */
export function queryVisibleTiles(
  index: TileIndex,
  worldBounds: WorldBounds,
  overscan = index.overscan,
): string[] {
  const range = tilesForBounds(worldBounds, index.tileSize, overscan);
  const keys: string[] = [];
  for (let tx = range.minX; tx <= range.maxX; tx += 1) {
    for (let ty = range.minY; ty <= range.maxY; ty += 1) {
      keys.push(tileKey(tx, ty));
    }
  }
  return keys;
}

/** Visible item ids for a world viewport, including `pinnedIds` such as active/dragged cards. */
export function visibleItemIds(
  index: TileIndex,
  worldBounds: WorldBounds,
  pinnedIds: Iterable<string> = [],
): Set<string> {
  const ids = new Set<string>();
  for (const key of queryVisibleTiles(index, worldBounds)) {
    const bucket = index.tiles.get(key);
    if (!bucket) continue;
    for (const id of bucket) ids.add(id);
  }
  for (const id of pinnedIds) {
    if (index.itemById.has(id)) ids.add(id);
  }
  return ids;
}

/** Links whose both endpoints are currently materialized. */
export function visibleLinks(
  index: TileIndex,
  visibleIds: Set<string>,
): CanvasLink[] {
  const links: CanvasLink[] = [];
  const seen = new Set<string>();
  for (const id of visibleIds) {
    const touching = index.linksByItem.get(id);
    if (!touching) continue;
    for (const link of touching) {
      if (seen.has(link.id)) continue;
      if (visibleIds.has(link.source) && visibleIds.has(link.target)) {
        seen.add(link.id);
        links.push(link);
      }
    }
  }
  return links;
}

/** Full visible subset query used by the canvas renderer and diagnostics. */
export function queryVisibleGraph(
  index: TileIndex,
  worldBounds: WorldBounds,
  pinnedIds: Iterable<string> = [],
): VisibleGraph {
  const itemSet = visibleItemIds(index, worldBounds, pinnedIds);
  const itemIds = Array.from(itemSet);
  const links = visibleLinks(index, itemSet);
  return {
    itemIds,
    itemSet,
    links,
    tileKeys: queryVisibleTiles(index, worldBounds),
    totalItems: index.itemById.size,
    totalLinks: index.linkCount,
  };
}

/** Bounds of all items, or only `ids` when supplied (for initialFitIds on large graphs). */
export function boundsForItemIds(index: TileIndex, ids?: Iterable<string>): WorldBounds {
  const boxes: WorldBounds[] = [];
  if (ids) {
    for (const id of ids) {
      const point = index.positions[id];
      const size = index.sizes[id];
      if (point && size) boxes.push(boundsForRect(point, size));
    }
  } else {
    for (const id of index.itemById.keys()) {
      const point = index.positions[id];
      const size = index.sizes[id];
      if (point && size) boxes.push(boundsForRect(point, size));
    }
  }
  return unionBounds(boxes);
}

/** Compute a viewport that fits world bounds into the viewport container. */
export function fitViewportForBounds(
  bounds: WorldBounds,
  viewportSize: ViewportSize,
  options: { padding?: number; minZoom?: number; maxZoom?: number } = {},
): ViewportTransform {
  const padding = Math.min(0.8, Math.max(0, options.padding ?? 0.2));
  const minZoom = options.minZoom ?? 0.15;
  const maxZoom = options.maxZoom ?? 1.05;
  const width = Math.max(1, bounds.right - bounds.left);
  const height = Math.max(1, bounds.bottom - bounds.top);
  const availableWidth = Math.max(1, viewportSize.width * (1 - 2 * padding));
  const availableHeight = Math.max(1, viewportSize.height * (1 - 2 * padding));
  const zoom = Math.min(
    maxZoom,
    Math.max(minZoom, Math.min(availableWidth / width, availableHeight / height)),
  );
  const centerX = (bounds.left + bounds.right) / 2;
  const centerY = (bounds.top + bounds.bottom) / 2;
  return {
    x: viewportSize.width / 2 - centerX * zoom,
    y: viewportSize.height / 2 - centerY * zoom,
    zoom,
  };
}
