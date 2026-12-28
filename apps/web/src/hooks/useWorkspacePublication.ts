"use client";

import { useCallback, useEffect, useState } from "react";
import { ApiError } from "@/lib/apiClient";
import {
  getPublicationState,
  publishRoadmap,
  unpublishRoadmap,
  type RoadmapPublicationRequest,
  type RoadmapPublicationState,
} from "@/lib/publicationApi";

const LOAD_ERROR = "We couldn't load the gallery status for this roadmap. Please try again.";
const PUBLISH_ERROR = "We couldn't publish this roadmap to the gallery. Please try again.";
const UNPUBLISH_ERROR = "We couldn't remove this roadmap from the gallery. Please try again.";

function messageFor(error: unknown, fallback: string): string {
  if (error instanceof ApiError) return error.detail || fallback;
  return fallback;
}

export interface UseWorkspacePublicationResult {
  publication: RoadmapPublicationState | null;
  isLoading: boolean;
  loadError: string | null;
  actionError: string | null;
  action: "publish" | "unpublish" | null;
  publish: (request: RoadmapPublicationRequest) => Promise<RoadmapPublicationState | null>;
  unpublish: () => Promise<RoadmapPublicationState | null>;
  retry: () => void;
  clearActionError: () => void;
}

/** Load and mutate one workspace's public gallery listing (owner-only on server). */
export function useWorkspacePublication(
  workspaceId: string,
): UseWorkspacePublicationResult {
  const [publication, setPublication] = useState<RoadmapPublicationState | null>(null);
  const [isLoading, setIsLoading] = useState(Boolean(workspaceId));
  const [loadError, setLoadError] = useState<string | null>(null);
  const [actionError, setActionError] = useState<string | null>(null);
  const [action, setAction] = useState<"publish" | "unpublish" | null>(null);
  const [reloadToken, setReloadToken] = useState(0);

  useEffect(() => {
    if (!workspaceId) {
      setPublication(null);
      setIsLoading(false);
      setLoadError(null);
      return;
    }
    const controller = new AbortController();
    let active = true;
    setIsLoading(true);
    setLoadError(null);
    getPublicationState(workspaceId, controller.signal)
      .then((state) => {
        if (!active) return;
        setPublication(state);
        setIsLoading(false);
      })
      .catch((error: unknown) => {
        if (!active || controller.signal.aborted) return;
        setIsLoading(false);
        setLoadError(messageFor(error, LOAD_ERROR));
      });
    return () => {
      active = false;
      controller.abort();
    };
  }, [workspaceId, reloadToken]);

  const publish = useCallback(
    async (request: RoadmapPublicationRequest) => {
      if (!workspaceId) return null;
      setAction("publish");
      setActionError(null);
      try {
        const state = await publishRoadmap(workspaceId, request);
        setPublication(state);
        return state;
      } catch (error) {
        setActionError(messageFor(error, PUBLISH_ERROR));
        return null;
      } finally {
        setAction(null);
      }
    },
    [workspaceId],
  );

  const unpublish = useCallback(async () => {
    if (!workspaceId) return null;
    setAction("unpublish");
    setActionError(null);
    try {
      const state = await unpublishRoadmap(workspaceId);
      setPublication(state);
      return state;
    } catch (error) {
      setActionError(messageFor(error, UNPUBLISH_ERROR));
      return null;
    } finally {
      setAction(null);
    }
  }, [workspaceId]);

  const retry = useCallback(() => setReloadToken((token) => token + 1), []);
  const clearActionError = useCallback(() => setActionError(null), []);

  return {
    publication,
    isLoading,
    loadError,
    actionError,
    action,
    publish,
    unpublish,
    retry,
    clearActionError,
  };
}
