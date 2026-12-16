"use client";

import { useCallback, useEffect, useRef, useState } from "react";
import type { DecayAlert, ReviewSummary } from "@graphmind/shared";
import {
  getDecayAlerts,
  getReviewSummary,
  REVIEW_UPDATED_EVENT,
} from "@/lib/reviewApi";

export interface UseReviewSummaryResult {
  summary: ReviewSummary | null;
  alerts: DecayAlert[];
  isLoading: boolean;
  error: string | null;
  refresh: () => Promise<void>;
}

function isReviewSummary(value: unknown): value is ReviewSummary {
  return (
    typeof value === "object" &&
    value !== null &&
    typeof (value as { dueToday?: unknown }).dueToday === "number"
  );
}

function extractAlerts(value: unknown): DecayAlert[] {
  if (
    typeof value === "object" &&
    value !== null &&
    Array.isArray((value as { alerts?: unknown }).alerts)
  ) {
    return (value as { alerts: DecayAlert[] }).alerts;
  }
  return [];
}

/**
 * Shared review summary + decay-alert loader for the workspace sidebar,
 * review queue header, and gentle decay nudge. Refreshes on the
 * `review-schedule-updated` event dispatched after grading.
 */
export function useReviewSummary(
  workspaceId: string | null
): UseReviewSummaryResult {
  const [summary, setSummary] = useState<ReviewSummary | null>(null);
  const [alerts, setAlerts] = useState<DecayAlert[]>([]);
  const [isLoading, setIsLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const requestIdRef = useRef(0);
  const scopeRef = useRef<string | null>(workspaceId);

  const refresh = useCallback(async (): Promise<void> => {
    const target = scopeRef.current;
    if (!target) {
      setSummary(null);
      setAlerts([]);
      setError(null);
      setIsLoading(false);
      return;
    }
    const requestId = ++requestIdRef.current;
    setIsLoading(true);
    const [summaryResult, alertsResult] = await Promise.allSettled([
      getReviewSummary(target),
      getDecayAlerts(target),
    ]);
    if (requestId !== requestIdRef.current || scopeRef.current !== target) {
      return;
    }
    if (summaryResult.status === "fulfilled") {
      setSummary(isReviewSummary(summaryResult.value) ? summaryResult.value : null);
    } else {
      setSummary(null);
    }
    if (alertsResult.status === "fulfilled") {
      setAlerts(extractAlerts(alertsResult.value));
    } else {
      setAlerts([]);
    }
    const failure =
      summaryResult.status === "rejected"
        ? summaryResult.reason
        : alertsResult.status === "rejected"
          ? alertsResult.reason
          : null;
    setError(
      failure
        ? failure instanceof Error
          ? failure.message
          : "Could not load review reminders."
        : null
    );
    setIsLoading(false);
  }, []);

  useEffect(() => {
    scopeRef.current = workspaceId;
    setError(null);
    if (!workspaceId) {
      requestIdRef.current += 1;
      setSummary(null);
      setAlerts([]);
      setIsLoading(false);
      return;
    }
    void refresh();
    return () => {
      requestIdRef.current += 1;
    };
  }, [workspaceId, refresh]);

  useEffect(() => {
    if (!workspaceId || typeof window === "undefined") return;
    const handleUpdated = () => {
      void refresh();
    };
    window.addEventListener(REVIEW_UPDATED_EVENT, handleUpdated);
    return () => {
      window.removeEventListener(REVIEW_UPDATED_EVENT, handleUpdated);
    };
  }, [workspaceId, refresh]);

  return { summary, alerts, isLoading, error, refresh };
}
