import { it, expect } from "vitest";
import { reconcilePositions } from "../layoutState";
import type { CanvasLayout } from "../types";

it("retains dragged positions and camera while a new message or group arrives", () => {
  const current: CanvasLayout = {
    version: "spine-v1",
    topologyKey: "a",
    viewport: { x: 20, y: 30, zoom: 0.8 },
    positions: { a: { x: 600, y: 900 } },
    collapsedNodeIds: ["segment:b"], focusMode: true, focusNodeId: "segment:a",
  };
  const generated: CanvasLayout = {
    ...current,
    positions: { a: { x: 0, y: 0 }, b: { x: 0, y: 120 } },
  };
  expect(reconcilePositions(current, generated)).toEqual({
    ...generated,
    viewport: current.viewport,
    positions: { a: { x: 600, y: 900 }, b: { x: 0, y: 120 } },
  });
});

it("places new groups below manually moved cards instead of overlapping", () => {
  const current: CanvasLayout = {
    version: "spine-v1",
    topologyKey: "a",
    viewport: null,
    positions: { a: { x: 0, y: 120 } },
    collapsedNodeIds: [], focusMode: false, focusNodeId: null,
  };
  const generated = {
    ...current,
    positions: { a: { x: 0, y: 0 }, b: { x: 0, y: 120 } },
  };
  const layout = reconcilePositions(current, generated, {
    a: { width: 300, height: 200 },
  });
  expect(layout.positions.a).toEqual(current.positions.a);
  expect(layout.positions.b.y).toBeGreaterThanOrEqual(336);
});

it("restores manual topic placement after its phase is collapsed and expanded", () => {
  const current: CanvasLayout = {
    version: "spine-v1",
    topologyKey: "expanded",
    viewport: null,
    positions: { phase: { x: 0, y: 0 }, topic: { x: 550, y: 380 } },
    collapsedNodeIds: [], focusMode: false, focusNodeId: null,
  };
  const collapsed = reconcilePositions(current, {
    ...current,
    topologyKey: "collapsed",
    positions: { phase: { x: 0, y: 0 } },
  });
  const expanded = reconcilePositions(collapsed, {
    ...current,
    positions: { phase: { x: 0, y: 0 }, topic: { x: 0, y: 120 } },
  });
  expect(expanded.positions.topic).toEqual(current.positions.topic);
});

it("reconciles 10k new positions with spatial lookup in near-linear time", () => {
  const generatedPositions: Record<string, { x: number; y: number }> = {};
  for (let index = 0; index < 10000; index += 1) {
    generatedPositions[`n${index}`] = {
      x: (index % 100) * 320,
      y: Math.floor(index / 100) * 160,
    };
  }
  const current: CanvasLayout = {
    version: "spine-v1",
    topologyKey: "empty",
    viewport: { x: 1, y: 2, zoom: 0.5 },
    positions: {},
    collapsedNodeIds: [],
    focusMode: false,
    focusNodeId: null,
  };
  const generated: CanvasLayout = {
    version: "spine-v1",
    topologyKey: "large",
    viewport: null,
    positions: generatedPositions,
    collapsedNodeIds: [],
    focusMode: false,
    focusNodeId: null,
  };
  const started = performance.now();
  const layout = reconcilePositions(current, generated);
  const elapsed = performance.now() - started;
  expect(Object.keys(layout.positions)).toHaveLength(10000);
  expect(layout.positions.n0).toEqual({ x: 0, y: 0 });
  expect(layout.positions.n9999).toEqual({
    x: 99 * 320,
    y: 99 * 160,
  });
  expect(layout.viewport).toEqual(current.viewport);
  expect(elapsed).toBeLessThan(1500);
});

it("preserves collapse/focus view state and hidden positions while reconciling", () => {
  const current: CanvasLayout = {
    version: "spine-v1",
    topologyKey: "expanded",
    viewport: null,
    positions: { phase: { x: 0, y: 0 }, topic: { x: 550, y: 380 } },
    collapsedNodeIds: ["phase"],
    focusMode: true,
    focusNodeId: "phase",
  };
  const generated: CanvasLayout = {
    version: "spine-v1",
    topologyKey: "expanded",
    viewport: null,
    positions: { phase: { x: 0, y: 0 } },
    collapsedNodeIds: [],
    focusMode: false,
    focusNodeId: null,
  };
  const reconciled = reconcilePositions(current, generated);
  expect(reconciled.collapsedNodeIds).toEqual(["phase"]);
  expect(reconciled.focusMode).toBe(true);
  expect(reconciled.focusNodeId).toBe("phase");
  expect(reconciled.positions.topic).toEqual(current.positions.topic);
});
