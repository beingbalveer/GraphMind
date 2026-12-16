"use client";

import React, { memo } from "react";
import {
  BaseEdge,
  EdgeProps,
  getBezierPath,
  getSmoothStepPath,
} from "@xyflow/react";

export interface MindMapEdgeData {
  isActiveLineage?: boolean;
  highlightedContext?: string;
  isStreaming?: boolean;
  relationKind?: string;
  simple?: boolean;
  dimmed?: boolean;
}

export const MindMapEdge = memo(function MindMapEdge({
  id,
  sourceX,
  sourceY,
  targetX,
  targetY,
  sourcePosition,
  targetPosition,
  style = {},
  markerEnd,
  data,
}: EdgeProps) {
  const edgeData = (data || {}) as MindMapEdgeData;
  const isActive = edgeData.isActiveLineage;
  const isStreaming = edgeData.isStreaming;

  const [edgePath] = edgeData.simple
    ? getSmoothStepPath({
        sourceX,
        sourceY,
        sourcePosition,
        targetX,
        targetY,
        targetPosition,
        borderRadius: 0,
      })
    : getBezierPath({
        sourceX,
        sourceY,
        sourcePosition,
        targetX,
        targetY,
        targetPosition,
        curvature: 0.25,
      });

  return (
    <>
      <BaseEdge
        id={id}
        path={edgePath}
        markerEnd={markerEnd}
        style={{
          ...style,
          stroke: isActive
            ? "var(--border-strong, currentColor)"
            : "var(--canvas-connector, currentColor)",
          strokeWidth: isActive ? 2 : 1.5,
          strokeDasharray:
            edgeData.relationKind === "prerequisite" ||
            edgeData.relationKind === "alternative" ||
            (edgeData.simple && edgeData.relationKind === "containment")
              ? "4,4"
              : undefined,
          opacity: edgeData.dimmed ? 0.25 : 1,
          transition: "stroke 0.2s, stroke-width 0.2s, opacity 0.2s",
        }}
      />
    </>
  );
});
