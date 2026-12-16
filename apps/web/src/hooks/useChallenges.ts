"use client";

import { useCallback, useEffect, useState } from "react";
import { ApiError } from "@/lib/apiClient";
import {
  joinWeeklyChallenge,
  listWeeklyChallenges,
  type WeeklyChallengeView,
} from "@/lib/challengesApi";

const LOAD_ERROR = "We couldn't load weekly challenges. Please try again.";
const JOIN_ERROR = "We couldn't join that challenge. Please try again.";

function messageFor(error: unknown, fallback: string): string {
  if (error instanceof ApiError) return error.detail || fallback;
  return fallback;
}

export interface UseChallengesResult {
  items: WeeklyChallengeView[];
  isLoading: boolean;
  error: string | null;
  actionError: string | null;
  joiningId: string | null;
  join: (challengeId: string) => Promise<WeeklyChallengeView | null>;
  refresh: () => void;
  clearActionError: () => void;
}

/** List weekly challenges and join the starter roadmap from the active workspace. */
export function useChallenges(workspaceId?: string | null): UseChallengesResult {
  const [items, setItems] = useState<WeeklyChallengeView[]>([]);
  const [isLoading, setIsLoading] = useState(Boolean(workspaceId));
  const [error, setError] = useState<string | null>(null);
  const [actionError, setActionError] = useState<string | null>(null);
  const [joiningId, setJoiningId] = useState<string | null>(null);
  const [reloadToken, setReloadToken] = useState(0);

  useEffect(() => {
    if (!workspaceId) {
      setItems([]);
      setIsLoading(false);
      setError(null);
      return;
    }
    const controller = new AbortController();
    let active = true;
    setIsLoading(true);
    setError(null);
    listWeeklyChallenges(controller.signal)
      .then((response) => {
        if (!active) return;
        setItems(response.items);
        setIsLoading(false);
      })
      .catch((err: unknown) => {
        if (!active || controller.signal.aborted) return;
        setIsLoading(false);
        setError(messageFor(err, LOAD_ERROR));
      });
    return () => {
      active = false;
      controller.abort();
    };
  }, [workspaceId, reloadToken]);

  const join = useCallback(
    async (challengeId: string) => {
      if (!workspaceId) return null;
      setJoiningId(challengeId);
      setActionError(null);
      try {
        const updated = await joinWeeklyChallenge(challengeId, workspaceId);
        setItems((current) =>
          current.some((item) => item.id === updated.id)
            ? current.map((item) => (item.id === updated.id ? updated : item))
            : [...current, updated],
        );
        return updated;
      } catch (err) {
        setActionError(messageFor(err, JOIN_ERROR));
        return null;
      } finally {
        setJoiningId(null);
      }
    },
    [workspaceId],
  );

  const refresh = useCallback(() => setReloadToken((token) => token + 1), []);
  const clearActionError = useCallback(() => setActionError(null), []);

  return {
    items,
    isLoading,
    error,
    actionError,
    joiningId,
    join,
    refresh,
    clearActionError,
  };
}
