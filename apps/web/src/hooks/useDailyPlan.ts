"use client";
import { useCallback, useEffect, useRef, useState } from "react";
import { ApiError } from "@/lib/apiClient";
import { catchUpDailyPlan, readDailyPlan } from "@/lib/roadmapApi";
import type { DailyPlanData, LearningProfile } from "@/lib/roadmapTypes";

export function useDailyPlan(
  workspaceId: string | null | undefined,
  profile: LearningProfile | null | undefined,
  revisionId: string | null | undefined,
) {
  const enabled = Boolean(
    workspaceId && revisionId && profile?.targetDate && profile?.dailyMinutes,
  );
  const [state, setState] = useState<{
    plan: DailyPlanData | null;
    loading: boolean;
    error: string | null;
  }>({ plan: null, loading: false, error: null });
  const [catchUpError, setCatchUpError] = useState<string | null>(null);
  const [catchingUp, setCatchingUp] = useState(false);
  const [reload, setReload] = useState(0);
  const request = useRef<AbortController | null>(null);
  const catchUpBusy = useRef(false);
  const key = [
    workspaceId ?? "",
    profile?.targetDate ?? "",
    profile?.dailyMinutes ?? "",
    profile?.startDate ?? "",
    revisionId ?? "",
    reload,
  ].join("|");

  const load = useCallback(async () => {
    request.current?.abort();
    if (!workspaceId || !revisionId || !profile?.targetDate || !profile?.dailyMinutes) {
      setState({ plan: null, loading: false, error: null });
      setCatchUpError(null);
      return;
    }
    const controller = new AbortController();
    request.current = controller;
    setState((old) => ({ plan: old.plan, loading: true, error: null }));
    setCatchUpError(null);
    try {
      const plan = await readDailyPlan(workspaceId, controller.signal);
      if (!controller.signal.aborted)
        setState({ plan, loading: false, error: null });
    } catch (failure) {
      if (controller.signal.aborted) return;
      if (failure instanceof ApiError && failure.code === "PLAN_NOT_FOUND") {
        setState({ plan: null, loading: false, error: null });
        return;
      }
      setState({
        plan: null,
        loading: false,
        error:
          failure instanceof Error
            ? failure.message
            : "Could not load your daily plan.",
      });
    }
  }, [
    workspaceId,
    revisionId,
    profile?.targetDate,
    profile?.dailyMinutes,
    profile?.startDate,
    reload,
  ]);

  useEffect(() => {
    void load();
    return () => request.current?.abort();
  }, [load, key]);

  const catchUp = useCallback(async () => {
    if (!workspaceId || !revisionId || catchUpBusy.current) return;
    catchUpBusy.current = true;
    setCatchingUp(true);
    setCatchUpError(null);
    try {
      const plan = await catchUpDailyPlan(workspaceId);
      setState((old) => ({ ...old, plan, error: null }));
    } catch (failure) {
      setCatchUpError(
        failure instanceof Error
          ? failure.message
          : "Could not catch up one day. Try again.",
      );
    } finally {
      catchUpBusy.current = false;
      setCatchingUp(false);
    }
  }, [workspaceId, revisionId]);

  const retry = useCallback(() => setReload((value) => value + 1), []);

  return {
    enabled,
    plan: enabled ? state.plan : null,
    loading: enabled ? state.loading : false,
    error: enabled ? state.error : null,
    catchUpError: enabled ? catchUpError : null,
    catchingUp: enabled ? catchingUp : false,
    retry,
    catchUp,
  };
}

export type DailyPlanState = ReturnType<typeof useDailyPlan>;
