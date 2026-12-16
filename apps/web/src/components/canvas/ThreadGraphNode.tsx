"use client";

import React, { memo, useState } from "react";
import { Handle, Position, type NodeProps, type Node } from "@xyflow/react";
import { ChevronDown, ChevronRight, Globe, MoreHorizontal, Presentation, Trash2 } from "lucide-react";
import { DropdownMenu } from "@/components/ui/dropdown-menu";
import { ConfirmDialog } from "@/components/ui/confirm-dialog";
import { Button } from "@/components/ui/button";
import { Badge } from "@/components/ui/badge";
import { CanvasCard } from "./CanvasCard";
import type { NodeAnnotation } from "@/lib/annotationApi";
import { isChallengeNode } from "@/lib/canvas/conversationProjection";
import type { CanvasItem } from "@/lib/canvas/types";
import type { ConversationThread } from "@/lib/threadUtils";
import type { ConceptMasteryLevel, NodeHeatmapEntry } from "@graphmind/shared";

// Retain old projection type exports while its compatibility facade is available.
export type ZoomMode = "orb" | "capsule" | "detailed";
export interface ThreadMasteryInfo { level: ConceptMasteryLevel; score: number; primaryConcept?: string; totalConcepts?: number }
export interface ThreadNodeData extends Record<string, unknown> {
  thread: ConversationThread; zoomMode?: ZoomMode;
  onSelectThread?: (threadId: string) => void; onDeleteThread?: (threadId: string) => void;
  onTeachBackThread?: (nodeId: string) => void;
  masteryInfo?: ThreadMasteryInfo; isHeatmapMode?: boolean; heat?: NodeHeatmapEntry;
  reviewRequired?: boolean;
}

export function ConversationCanvasCard({ item, selected, streaming, onSelect, onDelete, onTeachBack, onEnrich, mastery, annotations, heat,
  reviewRequired = false, dimmed = false, collapsed = false, hiddenCount = 0, onToggleCollapse }: {
  item: CanvasItem; selected: boolean; streaming: boolean;
  onSelect: (id: string) => void; onDelete?: (id: string) => void;
  onTeachBack?: (nodeId: string) => void; onEnrich?: (id: string) => void;
  mastery?: ThreadMasteryInfo; annotations?: NodeAnnotation[];
  reviewRequired?: boolean;
  heat?: NodeHeatmapEntry;
  dimmed?: boolean; collapsed?: boolean; hiddenCount?: number;
  onToggleCollapse?: (itemId: string) => void;
}) {
  const [confirm, setConfirm] = useState(false);
  const title = item.title.replace(/\s+/g, " ").trim();
  const hasDelete = Boolean(onDelete && item.lane === "side");
  const menuItems = [
    ...(onTeachBack ? [{ label: "Teach it back", icon: <Presentation className="size-3.5" />, onClick: () => onTeachBack(item.selectionId) }] : []),
    ...(onEnrich
      ? [{ label: "Enrich this node", icon: <Globe className="size-3.5" />, onClick: () => onEnrich(item.selectionId) }]
      : []),
    ...(hasDelete ? [{ label: "Delete branch", icon: <Trash2 className="size-3.5" />, variant: "destructive" as const, onClick: () => setConfirm(true) }] : []),
  ];
  // Portalled confirmation events still bubble through the React node tree.
  return <div className="relative" data-canvas-node-wrapper={item.id} data-dimmed={dimmed ? "true" : undefined}
    data-collapsed={collapsed ? "true" : undefined} onClick={event => event.stopPropagation()}>
    <CanvasCard item={item} selected={selected} streaming={streaming} onSelect={onSelect} annotations={annotations} reviewRequired={reviewRequired} dimmed={dimmed} heat={heat} />
    {onToggleCollapse && <div className="nodrag absolute left-1 top-1" onClick={event => event.stopPropagation()}>
      <Button variant="ghost" size="iconSm" aria-expanded={!collapsed}
        aria-label={collapsed ? `Expand ${title}` : `Collapse ${title}`}
        title={collapsed ? "Expand branch" : "Collapse branch"}
        onClick={() => onToggleCollapse(item.id)}>
        {collapsed ? <ChevronRight aria-hidden="true" /> : <ChevronDown aria-hidden="true" />}
      </Button>
    </div>}
    {menuItems.length > 0 && <div className="nodrag absolute right-1 top-1" onClick={event => event.stopPropagation()}>
      <DropdownMenu trigger={<Button variant="ghost" size="iconSm" aria-label={`Actions for ${item.title}`}><MoreHorizontal /></Button>}
        items={menuItems} />
    </div>}
    {collapsed && hiddenCount > 0 && <div className="pointer-events-none absolute -bottom-2 left-1/2 -translate-x-1/2">
      <Badge variant="secondary" aria-label={`${hiddenCount} hidden ${hiddenCount === 1 ? "descendant" : "descendants"}`} className="shadow-2xs">
        +{hiddenCount} hidden
      </Badge>
    </div>}
    {mastery && <div className="pointer-events-none absolute bottom-3 right-3 max-w-3/5">
      <Badge variant={mastery.level === "mastered" ? "success" : mastery.level === "stale" ? "warning" : "secondary"}>
        {mastery.primaryConcept && <span className="truncate">{mastery.primaryConcept}</span>}
        <span>{mastery.level}</span><span>{Math.round(mastery.score * 100)}%</span>
      </Badge>
    </div>}
    <ConfirmDialog isOpen={confirm} onClose={() => setConfirm(false)} title="Delete branch?"
      description="This deletes this conversation branch and its nested branches. The main conversation stays available."
      confirmText="Delete branch" onConfirm={() => { if (onDelete) onDelete(item.threadId ?? item.selectionId); }} />
  </div>;
}

/** Compatibility renderer adopts the same cards; zoom never changes node identity. */
export const ThreadGraphNode = memo(function ThreadGraphNode({ data, targetPosition = Position.Top,
  sourcePosition = Position.Bottom }: NodeProps<Node<ThreadNodeData>>) {
  const { thread } = data;
  const lastMessage = thread.messages.at(-1);
  const isChallenge = Boolean(lastMessage && isChallengeNode(lastMessage));
  const challengeLanguage = isChallenge ? lastMessage?.metadata?.language : undefined;
  const item: CanvasItem = {
    id: `segment:${thread.id}`,
    kind: isChallenge ? "challenge" : "conversation",
    title: isChallenge ? "Code challenge" : thread.title,
    summary: thread.messages.at(-1)?.content.slice(0, 240),
    metaLabel: isChallenge && typeof challengeLanguage === "string"
      ? challengeLanguage
      : undefined,
    itemIds: thread.messages.map(message => message.id),
    selectionId: thread.leafNodeId, lane: thread.parentThreadId ? "side" : "spine",
    parentId: thread.parentThreadId ?? null, originId: thread.sourceMessageId ?? null, order: 0, threadId: thread.id,
  };
  return <div className="w-72">
    <Handle type="target" position={targetPosition} className="!size-1 !bg-canvas-connector" />
    <ConversationCanvasCard item={item} selected={thread.isActive} streaming={Boolean(thread.isStreaming)}
      onSelect={id => data.onSelectThread?.(id)} onDelete={data.onDeleteThread}
      onTeachBack={data.onTeachBackThread}
      mastery={data.isHeatmapMode ? data.masteryInfo : undefined}
      reviewRequired={data.reviewRequired} heat={data.heat} />
    <Handle type="source" position={sourcePosition} className="!size-1 !bg-canvas-connector" />
  </div>;
});
