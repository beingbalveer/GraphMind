import { describe, expect, it } from "vitest";
import {
  boundsForItemIds,
  buildTileIndex,
  fitViewportForBounds,
  queryVisibleGraph,
  queryVisibleTiles,
  tileKey,
  viewportToWorldBounds,
  visibleItemIds,
} from "../tileVirtualization";
import type { CanvasGraph, CanvasItem, CanvasPoint } from "../types";

function largeGraph(columns = 100, rows = 100) {
  const items: CanvasItem[] = [];
  const positions: Record<string, CanvasPoint> = {};
  const links: CanvasGraph["links"] = [];
  for (let row = 0; row < rows; row += 1) {
    for (let column = 0; column < columns; column += 1) {
      const id = `n${row * columns + column}`;
      items.push({
        id,
        kind: "conversation",
        title: id,
        itemIds: [id],
        selectionId: id,
        lane: "side",
        parentId: null,
        originId: null,
        order: row * columns + column,
      });
      positions[id] = { x: 40 + column * 400, y: 40 + row * 200 };
      if (column > 0) {
        const previous = `n${row * columns + column - 1}`;
        links.push({ id: `e${previous}`, source: previous, target: id, kind: "sequence" });
      }
    }
  }
  return { graph: { items, links } as CanvasGraph, positions };
}

describe("tile virtualization spatial index", () => {
  it("converts viewport pan and zoom into world bounds", () => {
    expect(viewportToWorldBounds({ x: 0, y: 0, zoom: 1 }, { width: 1000, height: 600 })).toEqual({
      left: 0,
      top: 0,
      right: 1000,
      bottom: 600,
    });
    const panned = viewportToWorldBounds({ x: -200, y: 100, zoom: 2 }, { width: 1000, height: 600 });
    expect(panned).toEqual({ left: 100, top: -50, right: 600, bottom: 250 });
    const zoomedOut = viewportToWorldBounds({ x: 0, y: 0, zoom: 0.5 }, { width: 1000, height: 600 });
    expect(zoomedOut).toEqual({ left: 0, top: 0, right: 2000, bottom: 1200 });
  });

  it("queries only tiles intersecting the viewport and overscan ring", () => {
    const { graph, positions } = largeGraph(4, 4);
    const index = buildTileIndex(graph, positions, { tileSize: 512, overscan: 1 });
    const bounds = { left: 0, top: 0, right: 600, bottom: 600 };
    const tiles = queryVisibleTiles(index, bounds);
    expect(tiles).toContain(tileKey(-1, -1));
    expect(tiles).toContain(tileKey(1, 1));
    expect(tiles).not.toContain(tileKey(5, 5));
    const visible = queryVisibleGraph(index, bounds);
    expect(visible.itemIds).toContain("n0");
    expect(visible.itemIds).not.toContain("n33");
  });

  it("renders a bounded subset of a 10k graph while keeping all graph data queryable", () => {
    const { graph, positions } = largeGraph(100, 100);
    expect(graph.items).toHaveLength(10000);
    const index = buildTileIndex(graph, positions, { tileSize: 512, overscan: 1 });
    expect(index.itemById.size).toBe(10000);
    expect(Object.keys(index.positions)).toHaveLength(10000);
    expect(index.graphBounds).toEqual({
      left: 40,
      top: 40,
      right: 40 + 99 * 400 + 300,
      bottom: 40 + 99 * 200 + 128,
    });

    const viewport = { x: 0, y: 0, zoom: 1 };
    const viewportSize = { width: 1024, height: 768 };
    const worldBounds = viewportToWorldBounds(viewport, viewportSize);
    const visible = queryVisibleGraph(index, worldBounds);
    expect(visible.totalItems).toBe(10000);
    expect(visible.itemIds.length).toBeGreaterThan(0);
    expect(visible.itemIds.length).toBeLessThan(120);
    expect(visible.itemIds).toContain("n0");
    expect(visible.itemIds).not.toContain("n9999");
    // Every rendered item is in the index and every graph item remains available.
    for (const id of visible.itemIds) expect(index.itemById.has(id)).toBe(true);
    expect(index.itemById.get("n9999")?.title).toBe("n9999");
    expect(index.positions.n9999).toEqual(positions.n9999);

    // Edges are culled to visible endpoints only.
    expect(visible.links.length).toBeLessThan(visible.itemIds.length);
    for (const link of visible.links) {
      expect(visible.itemSet.has(link.source)).toBe(true);
      expect(visible.itemSet.has(link.target)).toBe(true);
    }
    expect(visible.links.some((link) => link.id === "en9998")).toBe(false);
  });

  it("changes the visible subset when panning and zooming while preserving totals", () => {
    const { graph, positions } = largeGraph(100, 100);
    const index = buildTileIndex(graph, positions, { tileSize: 512, overscan: 1 });
    const first = queryVisibleGraph(
      index,
      viewportToWorldBounds({ x: 0, y: 0, zoom: 1 }, { width: 1024, height: 768 }),
    );
    expect(first.itemIds).toContain("n0");
    const panned = queryVisibleGraph(
      index,
      viewportToWorldBounds({ x: -20000, y: -10000, zoom: 1 }, { width: 1024, height: 768 }),
    );
    expect(panned.itemIds).not.toContain("n0");
    expect(panned.itemIds).toContain("n5050");
    expect(panned.totalItems).toBe(10000);
    const zoomedOut = queryVisibleGraph(
      index,
      viewportToWorldBounds({ x: 0, y: 0, zoom: 0.25 }, { width: 1024, height: 768 }),
    );
    expect(zoomedOut.itemIds.length).toBeGreaterThan(first.itemIds.length);
    expect(zoomedOut.itemIds.length).toBeLessThan(2000);
  });

  it("pins active or dragged items outside the viewport without revealing other offscreen nodes", () => {
    const { graph, positions } = largeGraph(100, 100);
    const index = buildTileIndex(graph, positions, { tileSize: 512, overscan: 1 });
    const worldBounds = { left: 0, top: 0, right: 800, bottom: 600 };
    const visible = visibleItemIds(index, worldBounds, ["n9999", "missing"]);
    expect(visible.has("n9999")).toBe(true);
    expect(visible.has("missing")).toBe(false);
    expect(visible.has("n5000")).toBe(false);
  });

  it("fits full or subset bounds into the viewport deterministically", () => {
    const { graph, positions } = largeGraph(10, 10);
    const index = buildTileIndex(graph, positions);
    const fullBounds = index.graphBounds;
    const fitted = fitViewportForBounds(fullBounds, { width: 1000, height: 800 }, {
      padding: 0.2,
      maxZoom: 1.05,
      minZoom: 0.15,
    });
    expect(Number.isFinite(fitted.x)).toBe(true);
    expect(Number.isFinite(fitted.y)).toBe(true);
    expect(fitted.zoom).toBeGreaterThanOrEqual(0.15);
    expect(fitted.zoom).toBeLessThanOrEqual(1.05);
    // Center of bounds maps to viewport center.
    const centerX = (fullBounds.left + fullBounds.right) / 2;
    const centerY = (fullBounds.top + fullBounds.bottom) / 2;
    expect(centerX * fitted.zoom + fitted.x).toBeCloseTo(500, 5);
    expect(centerY * fitted.zoom + fitted.y).toBeCloseTo(400, 5);

    const subset = boundsForItemIds(index, ["n0", "n1"]);
    expect(subset.left).toBe(positions.n0.x);
    expect(subset.right).toBeGreaterThan(positions.n1.x);
    const tiny = fitViewportForBounds({ left: 0, top: 0, right: 10, bottom: 10 }, { width: 500, height: 500 }, {
      maxZoom: 1.05,
    });
    expect(tiny.zoom).toBe(1.05);

    const empty = boundsForItemIds(index, ["unknown"]);
    expect(empty).toEqual({ left: 0, top: 0, right: 0, bottom: 0 });
  });
});
