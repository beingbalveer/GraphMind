"use client";

import React, { useCallback, useEffect, useMemo, useRef, useState } from "react";
import {
  ReactFlow,
  ReactFlowProvider,
  PanOnScrollMode,
  Handle,
  Position,
  MiniMap,
  useNodesState,
  useNodesInitialized,
  useReactFlow,
  useViewport,
  type Node,
  type NodeProps,
  type Edge,
  type CoordinateExtent,
} from "@xyflow/react";
import { CanvasControls } from "./CanvasControls";
import { MindMapEdge } from "./MindMapEdge";
import { PresenceLayer } from "./PresenceLayer";
import { Badge } from "@/components/ui/badge";
import type { CollaborationPeer } from "@/lib/collaboration/collabApi";
import type { DropdownMenuItemProps } from "@/components/ui/dropdown-menu";
import type {
  CanvasGraph,
  CanvasItem,
  CanvasLayout,
  CanvasBounds,
} from "@/lib/canvas/types";
import { layoutSpine } from "@/lib/canvas/spineLayout";
import { reconcilePositions } from "@/lib/canvas/layoutState";
import {
  layoutRoadmap,
  reconcileRoadmapPositions,
} from "@/lib/canvas/roadmapLayout";
import {
  boundsForItemIds,
  buildTileIndex,
  defaultItemSize,
  fitViewportForBounds,
  queryVisibleGraph,
  viewportToWorldBounds,
  type ViewportSize,
} from "@/lib/canvas/tileVirtualization";
import {
  MINIMAP_ZONE_COLORS,
  MINIMAP_ZONE_LABELS,
  MINIMAP_ZONES,
} from "@/lib/canvas/graphViewState";

export const CANVAS_VIRTUALIZATION_THRESHOLD = 300;
const DEFAULT_VIEWPORT_SIZE: ViewportSize = { width: 1280, height: 800 };

interface ItemData extends Record<string, unknown> {
  rendered: React.ReactNode;
  item: CanvasItem;
  focusedPeers?: CollaborationPeer[];
}

function peerInitials(name: string): string {
  const parts = name.trim().split(/\s+/).filter(Boolean);
  if (!parts.length) return "?";
  if (parts.length === 1) return parts[0].slice(0, 2).toUpperCase();
  return `${parts[0][0]}${parts[1][0]}`.toUpperCase();
}

export function CanvasNodeAvatars({ peers }: { peers?: CollaborationPeer[] }) {
  if (!peers?.length) return null;
  return (
    <div className="pointer-events-none absolute -right-2 -top-2 z-20 flex items-center gap-1">
      {peers.slice(0, 3).map((peer) => (
        <Badge
          key={peer.connectionId}
          variant="info"
          aria-label={`${peer.displayName} is focused on this node`}
          title={peer.displayName}
          className="h-5 min-w-5 justify-center px-1 py-0 text-2xs"
        >
          {peerInitials(peer.displayName)}
        </Badge>
      ))}
    </div>
  );
}

const ItemNode = ({ data }: NodeProps<Node<ItemData>>) => (
  <div className="relative">
    <Handle
      type="target"
      id="sequence"
      position={Position.Top}
      className="!size-1 !border-0 !bg-canvas-connector"
    />
    <Handle
      type="target"
      id="branch"
      position={Position.Left}
      className="!size-1 !border-0 !bg-canvas-connector"
    />
    {data.rendered}
    <CanvasNodeAvatars peers={data.focusedPeers} />
    <Handle
      type="source"
      id="sequence"
      position={Position.Bottom}
      className="!size-1 !border-0 !bg-canvas-connector"
    />
    <Handle
      type="source"
      id="branch"
      position={Position.Right}
      className="!size-1 !border-0 !bg-canvas-connector"
    />
    <Handle
      type="source"
      id="branch-left"
      position={Position.Left}
      className="!size-1 !border-0 !bg-canvas-connector"
    />
    <Handle
      type="target"
      id="branch-right"
      position={Position.Right}
      className="!size-1 !border-0 !bg-canvas-connector"
    />
  </div>
);
const nodeTypes = { canvasItem: ItemNode };
const edgeTypes = { mindMapEdge: MindMapEdge };

export interface CanvasSurfaceProps {
  graph: CanvasGraph;
  renderItem: (item: CanvasItem) => React.ReactNode;
  layout: CanvasLayout;
  onLayoutChange: (layout: CanvasLayout) => void;
  onSelect: (selectionId: string) => void;
  onPaneClick?: () => void;
  sidePanelWidth: number;
  advancedControls?: React.ReactNode;
  advancedItems?: DropdownMenuItemProps[];
  activeSelectionId?: string;
  activeItemIds?: Set<string>;
  showMinimap?: boolean;
  onToggleMinimap?: () => void;
  onFitViewRef?: React.MutableRefObject<(() => void) | null>;
  onCenterActiveRef?: React.MutableRefObject<(() => void) | null>;
  onAutoLayoutRef?: React.MutableRefObject<(() => void) | null>;
  readOnly?: boolean;
  ready?: boolean;
  layoutMode?: "spine" | "roadmap";
  showDependencies?: boolean;
  initialFitIds?: string[];
  presence?: {
    peers: CollaborationPeer[];
    onCursorMove?: (cursor: { x: number; y: number } | null) => void;
  };
  /** Items inside the focused branch; null/undefined means no focus dimming. */
  focusItemIds?: Set<string> | null;
  /** Zone color override for smart minimap nodes. */
  minimapNodeColor?: (nodeId: string) => string;
}

const EMPTY_PEERS: CollaborationPeer[] = [];

function Surface({
  graph,
  renderItem,
  layout,
  onLayoutChange,
  onSelect,
  onPaneClick,
  sidePanelWidth,
  advancedControls,
  advancedItems = [],
  activeSelectionId,
  activeItemIds,
  showMinimap = false,
  onToggleMinimap,
  onFitViewRef,
  onCenterActiveRef,
  onAutoLayoutRef,
  readOnly = false,
  ready = true,
  layoutMode = "spine",
  showDependencies = true,
  initialFitIds,
  presence,
  focusItemIds = null,
  minimapNodeColor,
}: CanvasSurfaceProps) {
  const makeLayout = layoutMode === "roadmap" ? layoutRoadmap : layoutSpine;
  const flow = useReactFlow<Node<ItemData>>();
  const initialized = useNodesInitialized();
  const viewport = useViewport();
  const { zoom } = viewport;
  const presencePeers = presence?.peers ?? EMPTY_PEERS;
  const [nodes, setNodes, onNodesChange] = useNodesState<Node<ItemData>>([]);
  const containerRef = useRef<HTMLDivElement>(null);
  const [containerSize, setContainerSize] = useState<ViewportSize>(() =>
    typeof window !== "undefined"
      ? {
          width: window.innerWidth || DEFAULT_VIEWPORT_SIZE.width,
          height: window.innerHeight || DEFAULT_VIEWPORT_SIZE.height,
        }
      : DEFAULT_VIEWPORT_SIZE,
  );
  const [draggedId, setDraggedId] = useState<string | null>(null);

  useEffect(() => {
    const element = containerRef.current;
    if (!element) return;
    const measure = () => {
      const rect =
        typeof element.getBoundingClientRect === "function"
          ? element.getBoundingClientRect()
          : null;
      const width =
        (rect && rect.width > 0 ? rect.width : 0) ||
        element.clientWidth ||
        (typeof window !== "undefined" ? window.innerWidth : 0) ||
        DEFAULT_VIEWPORT_SIZE.width;
      const height =
        (rect && rect.height > 0 ? rect.height : 0) ||
        element.clientHeight ||
        (typeof window !== "undefined" ? window.innerHeight : 0) ||
        DEFAULT_VIEWPORT_SIZE.height;
      setContainerSize((previous) =>
        previous.width === width && previous.height === height
          ? previous
          : { width, height },
      );
    };
    measure();
    const observer =
      typeof ResizeObserver !== "undefined" ? new ResizeObserver(measure) : null;
    observer?.observe(element);
    if (typeof window !== "undefined") window.addEventListener("resize", measure);
    return () => {
      observer?.disconnect();
      if (typeof window !== "undefined")
        window.removeEventListener("resize", measure);
    };
  }, []);

  const sizeFor = useCallback(
    (item: CanvasItem) => defaultItemSize(item, layoutMode),
    [layoutMode],
  );
  const tileIndex = useMemo(
    () => buildTileIndex(graph, layout.positions, { sizeFor }),
    [graph, layout.positions, sizeFor],
  );
  const virtualize = graph.items.length > CANVAS_VIRTUALIZATION_THRESHOLD;
  const pinnedIds = useMemo(() => {
    const ids = new Set<string>();
    if (activeSelectionId) {
      const active = graph.items.find(
        (item) =>
          item.selectionId === activeSelectionId ||
          item.itemIds.includes(activeSelectionId),
      );
      if (active) ids.add(active.id);
    }
    if (draggedId) ids.add(draggedId);
    return ids;
  }, [graph.items, activeSelectionId, draggedId]);
  const worldBounds = useMemo(
    () =>
      viewportToWorldBounds(
        { x: viewport.x, y: viewport.y, zoom: viewport.zoom },
        containerSize,
      ),
    [viewport.x, viewport.y, viewport.zoom, containerSize],
  );
  const visible = useMemo(
    () => queryVisibleGraph(tileIndex, worldBounds, pinnedIds),
    [tileIndex, worldBounds, pinnedIds],
  );
  const materializedItems = useMemo(() => {
    if (!virtualize) return graph.items;
    const items: CanvasItem[] = [];
    for (const id of visible.itemIds) {
      const item = tileIndex.itemById.get(id);
      if (item) items.push(item);
    }
    return items;
  }, [virtualize, graph.items, visible.itemIds, tileIndex]);

  const translateExtent = useMemo<CoordinateExtent>(() => {
    if (graph.items.length === 0) return [[-1000, -1000], [1000, 1000]];
    const margin = 120;
    const bounds = tileIndex.graphBounds;
    return [
      [bounds.left - margin, bounds.top - margin],
      [bounds.right + margin, bounds.bottom + margin],
    ];
  }, [graph.items.length, tileIndex]);
  const incomingPositions = useRef(layout.positions);
  const didInitialize = useRef(false);
  const appliedViewport = useRef<string | null>(null);
  const fitFrame = useRef<number | null>(null);
  const latest = useRef({ graph, layout, onLayoutChange });
  latest.current = { graph, layout, onLayoutChange };

  useEffect(() => {
    const changedPlacement = incomingPositions.current !== layout.positions;
    incomingPositions.current = layout.positions;
    setNodes((previous) => {
      const existing = new Map(previous.map((node) => [node.id, node]));
      return materializedItems.map((item) => {
        const old = existing.get(item.id);
        const focusedPeers = presencePeers.filter(
          (peer) =>
            Boolean(peer.focusNodeId) &&
            (peer.focusNodeId === item.id || item.itemIds.includes(peer.focusNodeId as string)),
        );
        const keepOld = Boolean(old && (!changedPlacement || old.dragging));
        return {
          ...old,
          id: item.id,
          type: "canvasItem",
          position: keepOld
            ? old!.position
            : (layout.positions[item.id] ?? old?.position ?? { x: 40, y: 40 }),
          style: {
            width:
              layoutMode === "roadmap"
                ? item.lane === "spine"
                  ? 220
                  : 240
                : item.lane === "spine"
                  ? 260
                  : 300,
          },
          data: { item, rendered: renderItem(item), focusedPeers },
        };
      });
    });
  }, [graph, materializedItems, renderItem, layout.positions, setNodes, layoutMode, presencePeers]);

  const fit = useCallback(() => {
    const panelRatio = sidePanelWidth / Math.max(1, window.innerWidth);
    const padding = Math.min(0.8, 0.2 + panelRatio);
    if (virtualize) {
      const bounds = tileIndex.graphBounds;
      if (bounds.right > bounds.left && bounds.bottom > bounds.top) {
        void flow.setViewport(
          fitViewportForBounds(bounds, containerSize, {
            padding,
            maxZoom: 1.05,
          }),
        );
        return;
      }
    }
    void flow.fitView({
      padding,
      maxZoom: 1.05,
      duration: 250,
    });
  }, [flow, sidePanelWidth, virtualize, tileIndex, containerSize]);
  const measuredBounds = useCallback(
    () => {
      const result: Record<string, CanvasBounds> = {};
      for (const item of graph.items) {
        const fallback = tileIndex.sizes[item.id] ?? defaultItemSize(item, layoutMode);
        result[item.id] = fallback;
      }
      for (const node of flow.getNodes()) {
        result[node.id] = {
          width: node.measured?.width ?? Number(node.style?.width ?? 300),
          height:
            node.measured?.height ?? (layoutMode === "roadmap" ? 64 : 128),
        };
      }
      return result;
    },
    [flow, layoutMode, graph.items, tileIndex],
  );
  const autoLayout = useCallback(() => {
    const state = latest.current;
    state.onLayoutChange({
      ...makeLayout(state.graph, measuredBounds()),
      viewport: state.layout.viewport,
    });
    requestAnimationFrame(fit);
  }, [fit, measuredBounds, makeLayout]);
  const center = useCallback(() => {
    const item = graph.items.find((candidate) =>
      candidate.itemIds.includes(activeSelectionId ?? ""),
    );
    if (!item) return;
    const point = layout.positions[item.id] ?? tileIndex.positions[item.id];
    const size = tileIndex.sizes[item.id] ?? defaultItemSize(item, layoutMode);
    if (point)
      void flow.setCenter(
        point.x + size.width / 2,
        point.y + size.height / 2,
        { zoom: Math.max(flow.getZoom(), 0.8), duration: 250 },
      );
  }, [
    graph.items,
    activeSelectionId,
    flow,
    layout.positions,
    tileIndex,
    layoutMode,
  ]);

  useEffect(() => {
    if (onFitViewRef) onFitViewRef.current = fit;
    if (onCenterActiveRef) onCenterActiveRef.current = center;
    if (onAutoLayoutRef) onAutoLayoutRef.current = autoLayout;
    return () => {
      if (onFitViewRef) onFitViewRef.current = null;
      if (onCenterActiveRef) onCenterActiveRef.current = null;
      if (onAutoLayoutRef) onAutoLayoutRef.current = null;
    };
  }, [
    fit,
    center,
    autoLayout,
    onFitViewRef,
    onCenterActiveRef,
    onAutoLayoutRef,
  ]);

  useEffect(() => {
    if (!ready || !initialized || !graph.items.length || didInitialize.current)
      return;
    didInitialize.current = true;
    if (layout.viewport) return;
    const generated = makeLayout(graph, measuredBounds());
    onLayoutChange(
      layoutMode === "roadmap"
        ? reconcileRoadmapPositions(layout, generated)
        : reconcilePositions(layout, generated, measuredBounds()),
    );
    fitFrame.current = requestAnimationFrame(() => {
      if (initialFitIds?.length) {
        if (virtualize) {
          const bounds = boundsForItemIds(tileIndex, initialFitIds);
          if (bounds.right > bounds.left && bounds.bottom > bounds.top) {
            void flow.setViewport(
              fitViewportForBounds(bounds, containerSize, {
                padding: 0.3,
                maxZoom: 1.05,
              }),
            );
            return;
          }
        }
        void flow.fitView({
          nodes: initialFitIds.map((id) => ({ id })),
          padding: 0.3,
          maxZoom: 1.05,
          duration: 250,
        });
      } else fit();
    });
  }, [
    ready,
    initialized,
    graph,
    layout,
    onLayoutChange,
    measuredBounds,
    fit,
    makeLayout,
    layoutMode,
    initialFitIds,
    flow,
    virtualize,
    tileIndex,
    containerSize,
  ]);
  useEffect(
    () => () => {
      if (fitFrame.current !== null) cancelAnimationFrame(fitFrame.current);
    },
    [],
  );

  useEffect(() => {
    if (!ready || !layout.viewport) return;
    const key = JSON.stringify(layout.viewport);
    if (appliedViewport.current === key) return;
    appliedViewport.current = key;
    void flow.setViewport(layout.viewport);
  }, [ready, layout.viewport, flow]);

  const byId = tileIndex.itemById;
  const candidateLinks = virtualize ? visible.links : graph.links;
  const edges: Edge[] = candidateLinks
    .filter((link) => {
      if (layoutMode !== "roadmap") return true;
      const bothSpine =
        byId.get(link.source)?.lane === "spine" &&
        byId.get(link.target)?.lane === "spine";
      if (link.kind === "containment" && bothSpine) return false;
      return (
        link.kind === "containment" ||
        (link.kind === "sequence" && bothSpine) ||
        showDependencies
      );
    })
    .map((link) => {
      const source = layout.positions[link.source],
        target = layout.positions[link.target];
      const vertical =
        layoutMode === "roadmap"
          ? source?.x === target?.x
          : link.kind === "sequence";
      const left =
        layoutMode === "roadmap" && source && target && target.x < source.x;
      const dimmed = Boolean(
        focusItemIds &&
          (!focusItemIds.has(link.source) || !focusItemIds.has(link.target)),
      );
      return {
        ...link,
        type: "mindMapEdge",
        sourceHandle: vertical ? "sequence" : left ? "branch-left" : "branch",
        targetHandle: vertical ? "sequence" : left ? "branch-right" : "branch",
        data: {
          isActiveLineage: Boolean(
            activeItemIds?.has(link.source) && activeItemIds?.has(link.target),
          ),
          relationKind: link.kind,
          simple: layoutMode === "roadmap",
          dimmed,
        },
      };
    });
  const handlePointerMove = (event: React.PointerEvent<HTMLDivElement>) => {
    if (!presence?.onCursorMove || !ready || readOnly) return;
    if (typeof flow.screenToFlowPosition !== "function") return;
    const point = flow.screenToFlowPosition({ x: event.clientX, y: event.clientY });
    presence.onCursorMove(point);
  };
  return (
    <div
      ref={containerRef}
      data-testid="canvas-surface"
      data-virtualized={String(virtualize)}
      data-total-items={String(graph.items.length)}
      data-rendered-items={String(nodes.length)}
      data-visible-tiles={String(virtualize ? visible.tileKeys.length : 0)}
      data-tile-size={String(tileIndex.tileSize)}
      className={`relative h-full w-full bg-canvas-background ${zoom < 0.6 ? "canvas-compact" : ""}`}
      onPointerMove={presence?.onCursorMove ? handlePointerMove : undefined}
      onPointerLeave={presence?.onCursorMove ? () => presence.onCursorMove?.(null) : undefined}
    >
      <ReactFlow
        nodes={nodes}
        edges={edges}
        nodeTypes={nodeTypes}
        edgeTypes={edgeTypes}
        onNodesChange={onNodesChange}
        onNodeClick={(_, node) => onSelect(node.data.item.selectionId)}
        onPaneClick={onPaneClick}
        onEdgeClick={onPaneClick}
        onNodeDragStart={(_, node) => setDraggedId(node.id)}
        nodesConnectable={false}
        nodesDraggable={!readOnly}
        selectNodesOnDrag={false}
        panOnScroll
        panOnScrollMode={PanOnScrollMode.Vertical}
        zoomOnScroll={false}
        zoomOnPinch={false}
        zoomOnDoubleClick={false}
        minZoom={0.15}
        maxZoom={1.8}
        translateExtent={translateExtent}
        onNodeDragStop={(_, node) => {
          setDraggedId(null);
          if (readOnly) return;
          const state = latest.current;
          state.onLayoutChange({
            ...state.layout,
            positions: { ...state.layout.positions, [node.id]: node.position },
          });
        }}
        onMoveEnd={(_, viewport) => {
          appliedViewport.current = JSON.stringify(viewport);
          if (!ready || readOnly) return;
          const state = latest.current;
          state.onLayoutChange({ ...state.layout, viewport });
        }}
        onlyRenderVisibleElements
        className="touch-none"
      >
        {showMinimap && (
          <MiniMap
            nodeColor={(node) =>
              minimapNodeColor?.(node.id) ?? "var(--canvas-milestone)"
            }
            className="rounded-xl border border-border !bg-surface"
          />
        )}
      </ReactFlow>
      {presence && <PresenceLayer peers={presencePeers} viewport={viewport} />}
      {showMinimap && minimapNodeColor && (
        <div
          role="group"
          aria-label="Minimap legend"
          className="pointer-events-none absolute bottom-4 right-4 z-20 flex flex-wrap items-center gap-2 rounded-xl border border-border bg-surface px-2.5 py-2 text-2xs text-foreground-muted shadow-2xs"
        >
          {MINIMAP_ZONES.map((zone) => (
            <span key={zone} className="flex items-center gap-1">
              <span
                aria-hidden="true"
                className="size-2 rounded-full"
                style={{ backgroundColor: MINIMAP_ZONE_COLORS[zone] }}
              />
              {MINIMAP_ZONE_LABELS[zone]}
            </span>
          ))}
        </div>
      )}
      <div className="absolute left-4 top-4 z-20 flex items-center gap-2">
        <CanvasControls
          onFit={fit}
          onZoomIn={() => {
            void flow.zoomIn();
          }}
          onZoomOut={() => {
            void flow.zoomOut();
          }}
          items={[
            { label: "Auto layout", onClick: autoLayout, disabled: readOnly },
            { label: "Center active topic", onClick: center },
            {
              label: "Reset zoom",
              onClick: () => {
                void flow.zoomTo(1);
              },
            },
            ...(onToggleMinimap
              ? [
                  {
                    label: showMinimap ? "Hide minimap" : "Show minimap",
                    onClick: onToggleMinimap,
                  },
                ]
              : []),
            ...advancedItems,
          ]}
        />
        {advancedControls}
      </div>
    </div>
  );
}

export function CanvasSurface(props: CanvasSurfaceProps) {
  return (
    <ReactFlowProvider>
      <Surface {...props} />
    </ReactFlowProvider>
  );
}
