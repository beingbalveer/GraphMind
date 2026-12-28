"use client";

import { useCallback, useEffect, useRef, useState } from "react";
import {
  createNodeAnnotation,
  deleteNodeAnnotation,
  listWorkspaceAnnotations,
  updateNodeAnnotation,
  type CreateAnnotationInput,
  type NodeAnnotation,
  type UpdateAnnotationInput,
} from "@/lib/annotationApi";

function groupAnnotations(
  annotations: NodeAnnotation[]
): Record<string, NodeAnnotation[]> {
  const grouped: Record<string, NodeAnnotation[]> = {};
  for (const annotation of annotations) {
    const bucket = grouped[annotation.nodeId] ?? [];
    bucket.push(annotation);
    grouped[annotation.nodeId] = bucket;
  }
  return grouped;
}

export function useNodeAnnotations(workspaceId?: string) {
  const [annotationsByNode, setAnnotationsByNode] = useState<
    Record<string, NodeAnnotation[]>
  >({});
  const [isLoading, setIsLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const requestRef = useRef(0);

  const refresh = useCallback(async () => {
    const requestId = ++requestRef.current;
    if (!workspaceId) {
      setAnnotationsByNode({});
      setIsLoading(false);
      setError(null);
      return;
    }
    setIsLoading(true);
    try {
      const annotations = await listWorkspaceAnnotations(workspaceId);
      if (requestId !== requestRef.current) return;
      setAnnotationsByNode(groupAnnotations(annotations));
      setError(null);
    } catch (err) {
      if (requestId !== requestRef.current) return;
      setError(
        err instanceof Error
          ? err.message
          : "Could not load your annotations. Try again."
      );
    } finally {
      if (requestId === requestRef.current) setIsLoading(false);
    }
  }, [workspaceId]);

  useEffect(() => {
    void refresh();
  }, [refresh]);

  useEffect(() => {
    return () => {
      requestRef.current += 1;
    };
  }, []);

  const createAnnotation = useCallback(
    async (nodeId: string, input: CreateAnnotationInput) => {
      if (!workspaceId) return;
      setError(null);
      try {
        const created = await createNodeAnnotation(workspaceId, nodeId, input);
        setAnnotationsByNode((prev) => ({
          ...prev,
          [nodeId]: [...(prev[nodeId] ?? []), created],
        }));
      } catch (err) {
        setError(
          err instanceof Error ? err.message : "Could not save annotation."
        );
        throw err;
      }
    },
    [workspaceId]
  );

  const updateAnnotation = useCallback(
    async (
      nodeId: string,
      annotationId: string,
      input: UpdateAnnotationInput
    ) => {
      if (!workspaceId) return;
      setError(null);
      try {
        const updated = await updateNodeAnnotation(
          workspaceId,
          nodeId,
          annotationId,
          input
        );
        setAnnotationsByNode((prev) => ({
          ...prev,
          [nodeId]: (prev[nodeId] ?? []).map((annotation) =>
            annotation.id === annotationId ? updated : annotation
          ),
        }));
      } catch (err) {
        setError(
          err instanceof Error ? err.message : "Could not update annotation."
        );
        throw err;
      }
    },
    [workspaceId]
  );

  const deleteAnnotation = useCallback(
    async (nodeId: string, annotationId: string) => {
      if (!workspaceId) return;
      setError(null);
      try {
        await deleteNodeAnnotation(workspaceId, nodeId, annotationId);
        setAnnotationsByNode((prev) => ({
          ...prev,
          [nodeId]: (prev[nodeId] ?? []).filter(
            (annotation) => annotation.id !== annotationId
          ),
        }));
      } catch (err) {
        setError(
          err instanceof Error ? err.message : "Could not delete annotation."
        );
        throw err;
      }
    },
    [workspaceId]
  );

  return {
    annotationsByNode,
    isLoading,
    error,
    refresh,
    createAnnotation,
    updateAnnotation,
    deleteAnnotation,
    clearError: () => setError(null),
  };
}
