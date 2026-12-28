import React from "react";
import { act, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";
import type { CanvasGraph, CanvasItem, CanvasLayout, CanvasPoint } from "@/lib/canvas/types";

const camera = vi.hoisted(() => ({
  fitView: vi.fn(),
  zoomIn: vi.fn(),
  zoomOut: vi.fn(),
  setViewport: vi.fn(),
  setCenter: vi.fn(),
  getZoom: () => 0.9,
  getNodes: () => [],
  zoomTo: vi.fn(),
}));
const viewportState = vi.hoisted(() => ({
  current: { x: 0, y: 0, zoom: 1 },
}));

vi.mock("@xyflow/react", async () => {
  const real = await vi.importActual<typeof import("@xyflow/react")>("@xyflow/react");
  return {
    ...real,
    ReactFlowProvider: ({ children }: { children: React.ReactNode }) => <>{children}</>,
    useViewport: () => viewportState.current,
    useNodesInitialized: () => true,
    useReactFlow: () => camera,
    Handle: () => null,
    MiniMap: () => <div data-testid="minimap" />,
    ReactFlow: ({
      nodes,
      edges,
      nodeTypes,
      onNodeClick,
      onNodeDragStart,
      onNodeDragStop,
      translateExtent,
    }: {
      nodes: Array<{
        id: string;
        data: { item: CanvasItem; rendered: React.ReactNode };
        position: CanvasPoint;
        type: string;
      }>;
      edges: Array<{ id: string }>;
      nodeTypes: Record<string, React.ComponentType<{ data: unknown }>>;
      onNodeClick?: (event: null, node: unknown) => void;
      onNodeDragStart?: (event: null, node: unknown) => void;
      onNodeDragStop?: (event: null, node: unknown) => void;
      translateExtent?: [[number, number], [number, number]];
    }) => (
      <div
        data-testid="react-flow"
        data-translate-extent={JSON.stringify(translateExtent)}
      >
        <button
          type="button"
          aria-label="Select first node"
          onClick={() => nodes[0] && onNodeClick?.(null, nodes[0])}
        >
          Select
        </button>
        <button
          type="button"
          aria-label="Move first card"
          onClick={() => {
            if (!nodes[0]) return;
            onNodeDragStart?.(null, nodes[0]);
            onNodeDragStop?.(null, {
              ...nodes[0],
              position: { x: 900, y: 900 },
            });
          }}
        >
          Move
        </button>
        {nodes.map((node) => {
          const Component = nodeTypes[node.type];
          return (
            <div key={node.id} data-testid={`node:${node.id}`}>
              <Component data={node.data} />
            </div>
          );
        })}
        {edges.map((edge) => (
          <span key={edge.id} data-testid={`edge:${edge.id}`} />
        ))}
      </div>
    ),
  };
});

import { CanvasSurface, CANVAS_VIRTUALIZATION_THRESHOLD } from "../CanvasSurface";

function largeFixture(columns = 100, rows = 100) {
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
        links.push({
          id: `e${previous}`,
          source: previous,
          target: id,
          kind: "sequence",
        });
      }
    }
  }
  const graph: CanvasGraph = { items, links };
  const layout: CanvasLayout = {
    version: "spine-v1",
    positions,
    viewport: { x: 0, y: 0, zoom: 1 },
    topologyKey: "large",
    collapsedNodeIds: [],
    focusMode: false,
    focusNodeId: null,
  };
  return { graph, layout };
}

const renderItem = (item: CanvasItem) => <span>{item.title}</span>;

beforeEach(() => {
  viewportState.current = { x: 0, y: 0, zoom: 1 };
  camera.fitView.mockClear();
  camera.setViewport.mockClear();
  camera.setCenter.mockClear();
  camera.zoomIn.mockClear();
  camera.zoomOut.mockClear();
  camera.zoomTo.mockClear();
});

describe("canvas tile chunking virtualization", () => {
  it("renders only the visible tiles of a 10k node graph while keeping full graph data", async () => {
    const { graph, layout } = largeFixture();
    expect(graph.items.length).toBe(10000);
    expect(graph.items.length).toBeGreaterThan(CANVAS_VIRTUALIZATION_THRESHOLD);
    const onSelect = vi.fn();
    render(
      <CanvasSurface
        graph={graph}
        renderItem={renderItem}
        layout={layout}
        onLayoutChange={vi.fn()}
        onSelect={onSelect}
        sidePanelWidth={0}
      />,
    );
    const surface = screen.getByTestId("canvas-surface");
    await waitFor(() => expect(Number(surface.getAttribute("data-rendered-items"))).toBeGreaterThan(0));
    expect(surface).toHaveAttribute("data-virtualized", "true");
    expect(surface).toHaveAttribute("data-total-items", "10000");
    const rendered = Number(surface.getAttribute("data-rendered-items"));
    expect(rendered).toBeLessThan(120);
    expect(document.querySelectorAll('[data-testid^="node:"]').length).toBe(rendered);
    expect(Number(surface.getAttribute("data-visible-tiles"))).toBeGreaterThan(0);
    // All 10k graph entries remain queryable by diagnostics/full data, not only DOM.
    expect(screen.getByTestId("node:n0")).toBeInTheDocument();
    expect(screen.queryByTestId("node:n9999")).not.toBeInTheDocument();

    // Visible edges are materialized; offscreen links are culled.
    const edgeCount = document.querySelectorAll('[data-testid^="edge:"]').length;
    expect(edgeCount).toBeGreaterThan(0);
    expect(edgeCount).toBeLessThan(graph.links.length);
    expect(screen.queryByTestId("edge:en9998")).not.toBeInTheDocument();

    // Translate extent still covers the full layout bounds, not just visible nodes.
    const extent = JSON.parse(screen.getByTestId("react-flow").getAttribute("data-translate-extent") ?? "null");
    expect(extent[1][0]).toBeGreaterThan(39000);
    expect(extent[1][1]).toBeGreaterThan(19000);

    fireEvent.click(screen.getByRole("button", { name: "Select first node" }));
    expect(onSelect).toHaveBeenCalledWith("n0");
  });

  it("updates the visible subset on pan without changing totals and keeps selection/drag wired", async () => {
    const { graph, layout } = largeFixture();
    const onLayoutChange = vi.fn();
    const { rerender } = render(
      <CanvasSurface
        graph={graph}
        renderItem={renderItem}
        layout={layout}
        onLayoutChange={onLayoutChange}
        onSelect={vi.fn()}
        sidePanelWidth={0}
      />,
    );
    await waitFor(() => expect(screen.getByTestId("node:n0")).toBeInTheDocument());
    expect(screen.queryByTestId("node:n5050")).not.toBeInTheDocument();

    viewportState.current = { x: -20000, y: -10000, zoom: 1 };
    rerender(
      <CanvasSurface
        graph={graph}
        renderItem={renderItem}
        layout={layout}
        onLayoutChange={onLayoutChange}
        onSelect={vi.fn()}
        sidePanelWidth={0}
      />,
    );
    await waitFor(() => expect(screen.getByTestId("node:n5050")).toBeInTheDocument());
    expect(screen.queryByTestId("node:n0")).not.toBeInTheDocument();
    expect(screen.getByTestId("canvas-surface")).toHaveAttribute("data-total-items", "10000");
    expect(
      Number(screen.getByTestId("canvas-surface").getAttribute("data-rendered-items")),
    ).toBeLessThan(120);

    fireEvent.click(screen.getByRole("button", { name: "Move first card" }));
    expect(onLayoutChange).toHaveBeenCalled();
    const updated = onLayoutChange.mock.calls[0][0] as CanvasLayout;
    expect(Object.values(updated.positions).some((point) => point.x === 900 && point.y === 900)).toBe(true);
  });

  it("fits, centers, and auto-layouts against full layout bounds for large graphs", async () => {
    const { graph, layout } = largeFixture();
    const onLayoutChange = vi.fn();
    const fitRef = { current: null as (() => void) | null };
    const centerRef = { current: null as (() => void) | null };
    const autoRef = { current: null as (() => void) | null };
    render(
      <CanvasSurface
        graph={graph}
        renderItem={renderItem}
        layout={layout}
        onLayoutChange={onLayoutChange}
        onSelect={vi.fn()}
        sidePanelWidth={0}
        activeSelectionId="n5000"
        onFitViewRef={fitRef}
        onCenterActiveRef={centerRef}
        onAutoLayoutRef={autoRef}
      />,
    );
    await waitFor(() => expect(screen.getByTestId("node:n5000")).toBeInTheDocument());
    camera.setViewport.mockClear();

    act(() => fitRef.current?.());
    expect(camera.setViewport).toHaveBeenCalledTimes(1);
    const fitted = camera.setViewport.mock.calls[0][0] as {
      x: number;
      y: number;
      zoom: number;
    };
    expect(Number.isFinite(fitted.x)).toBe(true);
    expect(Number.isFinite(fitted.y)).toBe(true);
    expect(fitted.zoom).toBeGreaterThanOrEqual(0.15);
    expect(fitted.zoom).toBeLessThanOrEqual(1.05);

    act(() => centerRef.current?.());
    expect(camera.setCenter).toHaveBeenCalledWith(190, 10104, {
      zoom: 0.9,
      duration: 250,
    });

    act(() => autoRef.current?.());
    expect(onLayoutChange).toHaveBeenCalled();
    const auto = onLayoutChange.mock.calls.at(-1)?.[0] as CanvasLayout;
    expect(Object.keys(auto.positions)).toHaveLength(10000);
  });

  it("keeps the existing full-render path for small graphs", async () => {
    const items: CanvasItem[] = Array.from({ length: 5 }, (_, index) => ({
      id: `s${index}`,
      kind: "conversation",
      title: `Small ${index}`,
      itemIds: [`s${index}`],
      selectionId: `s${index}`,
      lane: index === 0 ? "spine" : "side",
      parentId: index === 0 ? null : "s0",
      originId: null,
      order: index,
    }));
    const positions: Record<string, CanvasPoint> = Object.fromEntries(
      items.map((item, index) => [item.id, { x: 40 + index * 320, y: 40 }]),
    );
    const graph: CanvasGraph = { items, links: [] };
    const layout: CanvasLayout = {
      version: "spine-v1",
      positions,
      viewport: { x: 0, y: 0, zoom: 1 },
      topologyKey: "small",
      collapsedNodeIds: [],
      focusMode: false,
      focusNodeId: null,
    };
    render(
      <CanvasSurface
        graph={graph}
        renderItem={renderItem}
        layout={layout}
        onLayoutChange={vi.fn()}
        onSelect={vi.fn()}
        sidePanelWidth={0}
      />,
    );
    const surface = screen.getByTestId("canvas-surface");
    await waitFor(() => expect(surface).toHaveAttribute("data-rendered-items", "5"));
    expect(surface).toHaveAttribute("data-virtualized", "false");
    for (const item of items) expect(screen.getByTestId(`node:${item.id}`)).toBeInTheDocument();
  });
});
