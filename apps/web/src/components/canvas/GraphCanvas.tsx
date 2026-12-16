"use client";

import React, { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { Brain, Flame } from "lucide-react";
import { getAncestorPath, type ConversationTree, type TreeNode, type WorkspaceMasteryHeatmap, type WorkspaceMasterySummary, type WorkspaceTimelineResponse } from "@graphmind/shared";
import { projectConversation, filterConversationByTime } from "@/lib/canvas/conversationProjection";
import { canvasTopologyKey, layoutSpine } from "@/lib/canvas/spineLayout";
import { reconcilePositions } from "@/lib/canvas/layoutState";
import { getWorkspaceMastery, getWorkspaceMasteryHeatmap, getWorkspaceTimeline } from "@/lib/workspaceApi";
import type { NodeAnnotation } from "@/lib/annotationApi";
import { collectAnnotationsForNodeIds } from "@/components/annotations/AnnotationIndicator";
import type { CanvasItem, CanvasLayout } from "@/lib/canvas/types";
import { applyCollapse, focusBranchIds, minimapZone, minimapZoneColor } from "@/lib/canvas/graphViewState";
import { cn } from "@/lib/utils";
import { CanvasSurface } from "./CanvasSurface";
import { ConversationCanvasCard, type ThreadMasteryInfo } from "./ThreadGraphNode";
import { TimelineReplayBar } from "./TimelineReplayBar";
import { KnowledgeSignalsPanel } from "./KnowledgeSignalsPanel";
import {
  HEAT_SHAPE_CUES,
  HEAT_SWATCH_CLASSES,
  HEAT_TEMPERATURE_DESCRIPTIONS,
  HEAT_TEMPERATURE_LABELS,
  HEAT_TEMPERATURE_ORDER,
  resolveHeatmapEntry,
} from "./masteryHeatmap";
import { GhostSuggestions } from "./GhostSuggestions";
import { CrossWorkspaceNotice } from "./CrossWorkspaceNotice";
import { EnrichNodeAction } from "./EnrichNodeAction";
import { Button } from "@/components/ui/button";
import { Drawer } from "@/components/ui/drawer";
import { Skeleton } from "@/components/ui/skeleton";
import { TeachBackModal } from "@/components/teachback/TeachBackModal";
import { WeeklyKnowledgeReportCard } from "@/components/curator/WeeklyKnowledgeReportCard";
import type { TeachBackGenerationConfig } from "@/lib/teachBackApi";
import { useCanvasLayout } from "@/hooks/useCanvasLayout";
import { useCollaboration } from "@/hooks/useCollaboration";

export interface GraphCanvasProps {
  tree: ConversationTree | null; workspaceId?: string; chatId?: string; isStreaming?: boolean;
  /** When true, the canvas viewport shows a loading skeleton instead of the empty state. */
  loading?: boolean;
  onSelectNode: (nodeId: string) => void;
  onExploreBranch?: (nodeId: string, contextText?: string) => void;
  onSwitchToChat?: (nodeId: string) => void;
  onDeleteBranch?: (nodeId: string) => void;
  /** Refresh the tree and select a newly persisted discovery/enrichment node. */
  onDiscoveryNodeCreated?: (nodeId: string) => void | Promise<void>;
  onRetry?: () => void;
  onFitViewRef?: React.MutableRefObject<(() => void) | null>;
  onCenterActiveRef?: React.MutableRefObject<(() => void) | null>;
  onAutoLayoutRef?: React.MutableRefObject<(() => void) | null>;
  onPaneClick?: () => void; isSidePeekOpen?: boolean;
  /** Message node ids whose persisted FSRS state is at risk of forgetting. */
  reviewNodeIds?: ReadonlySet<string>;
  annotationsByNode?: Record<string, NodeAnnotation[]>;
  /** Start a focused chat prompt from a prioritized gap ("Start exploring"). */
  onStartTopic?: (
    prompt: string
  ) => void | boolean | Promise<void | boolean>;
  teachBackGenerationConfig?: TeachBackGenerationConfig;
}

export function GraphCanvas({ tree, workspaceId, chatId, isStreaming = false, loading = false, onSelectNode, onDeleteBranch,
  onDiscoveryNodeCreated, onFitViewRef, onCenterActiveRef, onAutoLayoutRef, onPaneClick, isSidePeekOpen = false, reviewNodeIds,
  annotationsByNode, onStartTopic, teachBackGenerationConfig }: GraphCanvasProps) {
  const [showMinimap, setShowMinimap] = useState(false);
  const [showMastery, setShowMastery] = useState(false);
  const [showSignals, setShowSignals] = useState(false);
  const [replay, setReplay] = useState(false);
  const [showWeeklyReport, setShowWeeklyReport] = useState(true);
  const [reopenWeeklyReport, setReopenWeeklyReport] = useState(false);
  const [enrichTarget, setEnrichTarget] = useState<{ nodeId: string; token: number } | null>(null);
  const enrichToken = useRef(0);
  const [teachBackTarget, setTeachBackTarget] = useState<{ nodeId: string; preview: string } | null>(null);
  const [mastery, setMastery] = useState<WorkspaceMasterySummary | null>(null);
  const [heatmap, setHeatmap] = useState<WorkspaceMasteryHeatmap | null>(null);
  const [timeline, setTimeline] = useState<WorkspaceTimelineResponse | null>(null);
  const [eventIndex, setEventIndex] = useState(0);
  const [playing, setPlaying] = useState(false);
  const [speed, setSpeed] = useState(1);
  const [error, setError] = useState<string | null>(null);
  const request = useRef(0);
  const heatmapRequest = useRef(0);
  const loadMastery = useCallback(async () => {
    if (!workspaceId) return;
    const id = ++request.current;
    try { const data = await getWorkspaceMastery(workspaceId); if (!data) throw new Error("Mastery unavailable"); if (id === request.current) { setMastery(data); setError(null); } }
    catch { if (id === request.current) setError("Could not load mastery. Try opening it again."); }
  }, [workspaceId]);
  const loadHeatmap = useCallback(async () => {
    if (!workspaceId) return;
    const id = ++heatmapRequest.current;
    try {
      const data = await getWorkspaceMasteryHeatmap(workspaceId);
      if (!data) throw new Error("Heatmap unavailable");
      if (id === heatmapRequest.current) { setHeatmap(data); setError(null); }
    } catch {
      if (id === heatmapRequest.current) setError("Could not load mastery heatmap. Try opening it again.");
    }
  }, [workspaceId]);
  const loadTimeline = useCallback(async () => {
    if (!workspaceId) return;
    try { const data = await getWorkspaceTimeline(workspaceId); if (!data) throw new Error("Timeline unavailable"); setTimeline(data); setEventIndex(Math.max(0, data.events.length - 1)); setError(null); }
    catch { setError("Could not load timeline. Try opening it again."); }
  }, [workspaceId]);
  useEffect(() => {
    setShowWeeklyReport(true);
    setReopenWeeklyReport(false);
  }, [workspaceId]);
  useEffect(() => {
    if (!showMastery && !showMinimap) return;
    void loadMastery();
    void loadHeatmap();
    const updated = () => { void loadMastery(); void loadHeatmap(); };
    window.addEventListener("concept-mastery-updated", updated);
    return () => { request.current++; heatmapRequest.current++; window.removeEventListener("concept-mastery-updated", updated); };
  }, [showMastery, showMinimap, loadMastery, loadHeatmap]);
  useEffect(() => { if (replay) void loadTimeline(); else setPlaying(false); }, [replay, loadTimeline]);
  useEffect(() => {
    if (!replay) return;
    const onKeyDown = (event: KeyboardEvent) => {
      if (event.key !== "Escape") return;
      setReplay(false);
      setPlaying(false);
    };
    window.addEventListener("keydown", onKeyDown);
    return () => window.removeEventListener("keydown", onKeyDown);
  }, [replay]);
  useEffect(() => {
    if (!playing || !timeline?.events.length) return;
    const timer = setInterval(() => setEventIndex(index => {
      if (index >= timeline.events.length - 1) { setPlaying(false); return index; }
      return index + 1;
    }), Math.max(250, 1200 / speed));
    return () => clearInterval(timer);
  }, [playing, timeline, speed]);
  const visibleTree = useMemo(() => tree && replay && timeline?.events[eventIndex]
    ? filterConversationByTime(tree, timeline.events[eventIndex].timestamp) : tree, [tree, replay, timeline, eventIndex]);
  const liveGraph = useMemo(() => tree ? projectConversation(tree) : { items: [], links: [] }, [tree]);
  const graph = useMemo(() => visibleTree ? projectConversation(visibleTree) : { items: [], links: [] }, [visibleTree]);
  const replayTopology = canvasTopologyKey(graph);
  const effectiveChatId = chatId ?? tree?.rootNodeId;
  const {
    layout: storedLayout, setLayout: setStoredLayout, ready: storedReady,
    loadError: storedLoadError, saveState: storedSaveState, conflict: storedConflict,
    reload: storedReload, retrySave: storedRetrySave,
  } = useCanvasLayout(workspaceId, effectiveChatId, "conversation");
  const collaboration = useCollaboration({
    workspaceId,
    chatId: effectiveChatId,
    kind: "conversation",
    layout: storedLayout,
  });
  const {
    enabled: collabEnabled,
    peers: collabPeers,
    setCursor: setCollabCursor,
    setFocusNode: setCollabFocusNode,
  } = collaboration;
  const generated = useMemo(() => layoutSpine(liveGraph, {}), [liveGraph]);
  const liveLayout = storedLayout ?? generated;
  const graphReady = Boolean(liveGraph.items.length && tree?.rootNodeId === (chatId ?? tree?.rootNodeId));
  const [replayLayout, setReplayLayout] = useState(() => layoutSpine(graph, {}));
  useEffect(() => {
    if (storedReady && graphReady) setStoredLayout(current => current ? reconcilePositions(current, generated) : generated);
  }, [storedReady, graphReady, generated, setStoredLayout]);
  useEffect(() => {
    if (!collabEnabled) return;
    setCollabFocusNode(tree?.activeNodeId ?? null);
  }, [collabEnabled, setCollabFocusNode, tree?.activeNodeId]);
  useEffect(() => { if (replay) setReplayLayout(reconcilePositions(liveLayout, layoutSpine(graph, {}))); }, [replay, replayTopology, liveLayout, graph]);
  const layout = replay ? replayLayout : liveLayout;
  const collapsedIds = useMemo(() => liveLayout.collapsedNodeIds ?? [], [liveLayout.collapsedNodeIds]);
  const collapsedSet = useMemo(() => new Set(collapsedIds), [collapsedIds]);
  const collapsedView = useMemo(() => applyCollapse(graph, collapsedSet), [graph, collapsedSet]);
  const activeItemId = useMemo(
    () => liveGraph.items.find(item => item.itemIds.includes(tree?.activeNodeId ?? ""))?.id ?? null,
    [liveGraph, tree?.activeNodeId],
  );
  const focusMode = Boolean(liveLayout.focusMode);
  const focusNodeId = liveLayout.focusNodeId ?? activeItemId;
  const focusItemIds = useMemo(
    () => focusMode && focusNodeId ? focusBranchIds(collapsedView.graph, focusNodeId) : null,
    [focusMode, focusNodeId, collapsedView.graph],
  );
  useEffect(() => {
    if (replay || !storedReady || !graphReady || !focusMode || !activeItemId) return;
    if (liveLayout.focusNodeId === activeItemId) return;
    setStoredLayout(current => {
      const base = current ?? liveLayout;
      if (base.focusNodeId === activeItemId) return base;
      return { ...base, focusNodeId: activeItemId };
    });
  }, [replay, storedReady, graphReady, focusMode, activeItemId, liveLayout, setStoredLayout]);
  const toggleCollapse = useCallback((nodeId: string) => {
    if (replay) return;
    setStoredLayout(current => {
      const base = current ?? generated;
      const next = new Set(base.collapsedNodeIds ?? []);
      if (next.has(nodeId)) next.delete(nodeId);
      else next.add(nodeId);
      return { ...base, collapsedNodeIds: [...next].sort() };
    });
  }, [replay, setStoredLayout, generated]);
  const toggleFocusMode = useCallback(() => {
    if (replay) return;
    setStoredLayout(current => {
      const base = current ?? generated;
      const next = !base.focusMode;
      return {
        ...base,
        focusMode: next,
        focusNodeId: next ? (activeItemId ?? base.focusNodeId ?? null) : null,
      };
    });
  }, [replay, setStoredLayout, generated, activeItemId]);
  const applyLayoutChange = useCallback((next: CanvasLayout) => {
    if (replay) {
      setReplayLayout(next);
      return;
    }
    setStoredLayout(current => {
      if (!current) return next;
      const hiddenPositions = Object.fromEntries(
        Object.entries(current.positions).filter(([id]) => !(id in next.positions)),
      );
      return {
        ...next,
        positions: { ...hiddenPositions, ...next.positions },
        collapsedNodeIds: current.collapsedNodeIds ?? next.collapsedNodeIds ?? [],
        focusMode: current.focusMode ?? next.focusMode ?? false,
        focusNodeId: current.focusNodeId ?? next.focusNodeId ?? null,
        viewport: next.viewport ?? current.viewport,
      };
    });
  }, [replay, setStoredLayout]);
  const minimapNodeColor = useCallback((itemId: string) => {
    const item =
      collapsedView.graph.items.find(candidate => candidate.id === itemId) ??
      liveGraph.items.find(candidate => candidate.id === itemId);
    if (!item) return minimapZoneColor("ghost");
    return minimapZoneColor(minimapZone(item, mastery?.concepts));
  }, [collapsedView.graph, liveGraph, mastery]);
  const lineage = useMemo(() => new Set(tree ? getAncestorPath(tree, tree.activeNodeId).map(node => node.id) : []), [tree]);
  const activeItems = useMemo(() => new Set(graph.items.filter(item => item.itemIds.some(id => lineage.has(id))).map(item => item.id)), [graph, lineage]);
  const activeAssistantNodeId = useMemo(() => {
    if (!tree) return null;
    let current: TreeNode | undefined = tree.nodes[tree.activeNodeId];
    const seen = new Set<string>();
    while (current && !seen.has(current.id)) {
      seen.add(current.id);
      if (current.role === "assistant") return current.id;
      current = current.parentId ? tree.nodes[current.parentId] : undefined;
    }
    return null;
  }, [tree]);
  const handleDiscoveryNodeCreated = useCallback(async (nodeId: string) => {
    if (onDiscoveryNodeCreated) {
      await onDiscoveryNodeCreated(nodeId);
      return;
    }
    onSelectNode(nodeId);
  }, [onDiscoveryNodeCreated, onSelectNode]);
  const handleEnrichRequest = useCallback((nodeId: string) => {
    enrichToken.current += 1;
    setEnrichTarget({ nodeId, token: enrichToken.current });
  }, []);
  const renderItem = useCallback((item: CanvasItem) => {
    const concepts = showMastery ? mastery?.concepts.filter(concept => concept.nodeIds?.some(id => item.itemIds.includes(id))) ?? [] : [];
    const evidence: ThreadMasteryInfo | undefined = concepts.length ? {
      level: concepts[0].masteryLevel, score: concepts.reduce((sum, concept) => sum + concept.confidenceScore, 0) / concepts.length,
      primaryConcept: concepts[0].name, totalConcepts: concepts.length,
    } : undefined;
    const reviewRequired = Boolean(reviewNodeIds && item.itemIds.some(id => reviewNodeIds.has(id)));
    const itemAnnotations = collectAnnotationsForNodeIds(annotationsByNode, item.itemIds);
    const heat = showMastery ? resolveHeatmapEntry(heatmap, item) : undefined;
    const teachBackNode = tree
      ? [...item.itemIds]
          .reverse()
          .map((id) => tree.nodes[id])
          .find((node) => node?.role === "assistant" && node.content?.trim()) ??
        tree.nodes[item.selectionId]
      : undefined;
    const onTeachBack =
      !replay && workspaceId && teachBackNode
        ? () => setTeachBackTarget({ nodeId: teachBackNode.id, preview: teachBackNode.content })
        : undefined;
    const collapsed = collapsedSet.has(item.id);
    return <ConversationCanvasCard item={item} selected={activeItems.has(item.id)}
      streaming={isStreaming && item.itemIds.includes(tree?.activeNodeId ?? "")} onSelect={onSelectNode}
      onDelete={replay ? undefined : onDeleteBranch} onTeachBack={onTeachBack}
      mastery={evidence} annotations={itemAnnotations} reviewRequired={reviewRequired} heat={heat}
      onEnrich={!replay && workspaceId && chatId ? handleEnrichRequest : undefined}
      dimmed={Boolean(focusItemIds && !focusItemIds.has(item.id))}
      collapsed={collapsed}
      hiddenCount={collapsed ? collapsedView.hiddenCounts[item.id] ?? 0 : 0}
      onToggleCollapse={replay ? undefined : toggleCollapse} />;
  }, [showMastery, mastery, heatmap, activeItems, isStreaming, tree, onSelectNode, onDeleteBranch, replay, workspaceId, chatId,
    handleEnrichRequest, reviewNodeIds, annotationsByNode, focusItemIds, collapsedSet, collapsedView.hiddenCounts, toggleCollapse]);
  const enrichNodeId = enrichTarget?.nodeId ?? activeAssistantNodeId ?? tree?.activeNodeId ?? null;
  if (loading && !graphReady)
    return (
      <div
        role="status"
        aria-label="Loading canvas"
        className="flex h-full w-full items-center justify-center bg-canvas-background p-6"
      >
        <div className="flex w-full max-w-xl flex-col items-center gap-5">
          <div className="flex items-center gap-3">
            <Skeleton
              label=""
              aria-hidden="true"
              className="size-12 shrink-0 rounded-2xl"
            />
            <div className="space-y-2">
              <Skeleton label="" aria-hidden="true" className="h-3.5 w-36 rounded-lg" />
              <Skeleton label="" aria-hidden="true" className="h-3.5 w-24 rounded-lg" />
            </div>
          </div>
          <div className="flex items-end gap-4">
            {[0, 1, 2].map((i) => (
              <Skeleton
                key={i}
                label=""
                aria-hidden="true"
                className={i === 1 ? "mb-8 h-20 w-24 rounded-xl" : "h-16 w-24 rounded-xl"}
              />
            ))}
          </div>
        </div>
      </div>
    );
  if (!graph.items.length) return <div className="flex h-full items-center justify-center bg-canvas-background p-6 text-sm text-foreground-muted">
    {replay ? "No conversation at this point in the timeline." : "Your conversation will appear here."}
  </div>;
  return <div className="relative h-full w-full">
    <CanvasSurface graph={collapsedView.graph} renderItem={renderItem} layout={layout} onLayoutChange={applyLayoutChange}
      onSelect={onSelectNode} onPaneClick={onPaneClick} activeSelectionId={tree?.activeNodeId}
      activeItemIds={activeItems} sidePanelWidth={isSidePeekOpen ? 540 : 0} readOnly={replay || !storedReady}
      ready={storedReady && graphReady}
      focusItemIds={focusItemIds} minimapNodeColor={minimapNodeColor}
      showMinimap={showMinimap} onToggleMinimap={() => setShowMinimap(value => !value)}
      onFitViewRef={onFitViewRef} onCenterActiveRef={onCenterActiveRef} onAutoLayoutRef={onAutoLayoutRef}
      presence={collabEnabled ? {
        peers: collabPeers,
        onCursorMove: setCollabCursor,
      } : undefined}
      advancedControls={workspaceId ? (
        <Button
          variant={showMastery ? "secondary" : "ghost"}
          size="sm"
          aria-label="Mastery heatmap"
          aria-pressed={showMastery}
          className="rounded-xl border border-border bg-surface shadow-2xs"
          onClick={() => setShowMastery(value => !value)}
        >
          <Flame aria-hidden className="size-3.5" />
          <span>Heatmap</span>
        </Button>
      ) : undefined}
      advancedItems={[
        ...(replay ? [] : [{
          label: focusMode ? "Exit focus mode" : "Focus selected branch",
          onClick: toggleFocusMode,
        }]),
        ...(workspaceId ? [
          { label: showMastery ? "Hide mastery" : "Show mastery", onClick: () => setShowMastery(value => !value) },
          { label: "Knowledge signals", onClick: () => setShowSignals(true) },
          { label: "Weekly report", onClick: () => { if (!showWeeklyReport) setReopenWeeklyReport(true); setShowWeeklyReport(true); } },
          { label: replay ? "Exit timeline" : "Open timeline", onClick: () => setReplay(value => !value) },
        ] : []),
      ]} />
    {!replay && workspaceId && chatId && (
      <div className="pointer-events-none absolute right-4 top-4 z-20 flex max-h-[calc(100%-2rem)] w-80 max-w-[calc(100%-2rem)] flex-col gap-3 overflow-y-auto">
        {tree?.activeNodeId && (
          <CrossWorkspaceNotice workspaceId={workspaceId} nodeId={tree.activeNodeId} />
        )}
        {activeAssistantNodeId && !isStreaming && (
          <GhostSuggestions
            key={activeAssistantNodeId}
            workspaceId={workspaceId}
            nodeId={activeAssistantNodeId}
            onAccepted={handleDiscoveryNodeCreated}
          />
        )}
        {enrichNodeId && (
          <div className="pointer-events-auto flex flex-col gap-2 rounded-2xl border border-border bg-surface p-3 shadow-modal">
            <p className="text-2xs font-semibold uppercase tracking-wide text-foreground-muted">
              Grounded enrichment
            </p>
            <EnrichNodeAction
              key={enrichNodeId}
              workspaceId={workspaceId}
              nodeId={enrichNodeId}
              autoRunToken={enrichTarget?.nodeId === enrichNodeId ? enrichTarget.token : 0}
              onEnriched={handleDiscoveryNodeCreated}
            />
          </div>
        )}
      </div>
    )}
    {!replay && (storedLoadError || storedSaveState === "error") && <div role="alert" className="absolute bottom-4 right-4 z-20 flex items-center gap-2 rounded-xl border border-border bg-surface p-3 text-xs text-foreground-muted">
      {storedLoadError ?? (storedConflict ? "This canvas changed in another tab." : "Your canvas changes haven’t been saved.")}
      <Button size="sm" variant="ghost" onClick={storedLoadError || storedConflict ? () => { void storedReload(); } : storedRetrySave}>
        {storedLoadError ? "Retry load" : storedConflict ? "Reload latest" : "Retry save"}
      </Button>
    </div>}
    {error && <div role="alert" className="absolute bottom-4 left-4 flex items-center gap-2 rounded-xl border border-border bg-surface p-3 text-xs text-foreground-muted">
      {error}<Button size="sm" variant="ghost" onClick={() => setError(null)}>Dismiss</Button>
    </div>}
    {showMastery && workspaceId && (
      <div
        role="group"
        aria-label="Mastery heatmap legend"
        className="pointer-events-none absolute bottom-4 left-1/2 z-20 flex max-w-[calc(100%-2rem)] -translate-x-1/2 flex-wrap items-center justify-center gap-x-3 gap-y-1 rounded-xl border border-border bg-surface/95 px-3 py-2 text-2xs text-foreground-muted shadow-2xs"
      >
        <span className="font-semibold text-foreground">Mastery heatmap</span>
        {HEAT_TEMPERATURE_ORDER.map((temperature) => (
          <span key={temperature} className="inline-flex items-center gap-1">
            <span
              aria-hidden
              className={cn(
                "inline-flex size-4 items-center justify-center rounded-full border text-2xs leading-none",
                HEAT_SWATCH_CLASSES[temperature],
              )}
            >
              {HEAT_SHAPE_CUES[temperature]}
            </span>
            <span>
              <span className="font-medium text-foreground">
                {HEAT_TEMPERATURE_LABELS[temperature]}
              </span>{" "}
              {HEAT_TEMPERATURE_DESCRIPTIONS[temperature]}
            </span>
          </span>
        ))}
      </div>
    )}
    {replay && <TimelineReplayBar timeline={timeline} currentEventIndex={eventIndex} onSelectEventIndex={setEventIndex}
      isPlaying={playing} onTogglePlay={() => setPlaying(value => !value)} playbackSpeed={speed} onSpeedChange={setSpeed}
      onClose={() => { setReplay(false); setPlaying(false); }} visibleNodeCount={graph.items.length}
      totalNodeCount={Object.keys(tree?.nodes ?? {}).length} masteredConceptCount={mastery?.concepts.filter(concept => concept.masteryLevel === "mastered").length ?? 0}
      totalConceptCount={mastery?.totalConcepts ?? 0} />}
    {workspaceId && showWeeklyReport && (
      <div className="pointer-events-auto absolute left-4 top-4 z-20 max-h-[calc(100%-2rem)] w-full max-w-sm overflow-y-auto">
        <WeeklyKnowledgeReportCard
          workspaceId={workspaceId}
          showDismissed={reopenWeeklyReport}
          onDismissed={() => {
            setShowWeeklyReport(false);
            setReopenWeeklyReport(false);
          }}
          className="shadow-modal"
        />
      </div>
    )}
    {workspaceId && (
      <Drawer
        isOpen={showSignals}
        onClose={() => setShowSignals(false)}
        title="Knowledge signals"
        description="Explicit mastery, gaps, and recommendations"
        icon={<Brain className="size-4" />}
      >
        <KnowledgeSignalsPanel
          workspaceId={workspaceId}
          onSignalsChanged={() => { void loadMastery(); void loadHeatmap(); }}
          onStartTopic={onStartTopic}
        />
      </Drawer>
    )}
    {workspaceId && teachBackTarget && (
      <TeachBackModal
        isOpen
        onClose={() => setTeachBackTarget(null)}
        workspaceId={workspaceId}
        nodeId={teachBackTarget.nodeId}
        sourcePreview={teachBackTarget.preview}
        generationConfig={teachBackGenerationConfig}
      />
    )}
  </div>;
}
