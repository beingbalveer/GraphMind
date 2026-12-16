"use client";

import { useCallback, useEffect, useState } from "react";
import { ApiError } from "@/lib/apiClient";
import {
  acceptStudyBuddyInvite,
  addStudyBuddyNote,
  createStudyBuddyInvite,
  deleteStudyBuddyNote,
  getStudyBuddyState,
  revokeStudyBuddyPair,
  type BuddyInviteResponse,
  type BuddyNoteView,
  type StudyBuddyState,
} from "@/lib/studyBuddyApi";

const EMPTY_STATE: StudyBuddyState = { pair: null, signals: [], notes: [] };
const LOAD_ERROR = "We couldn't load your study buddy. Please try again.";
const INVITE_ERROR = "We couldn't create an invite code. Please try again.";
const ACCEPT_ERROR = "We couldn't accept that invite code. Check the code and try again.";
const NOTE_ERROR = "We couldn't save that note. Please try again.";
const DELETE_NOTE_ERROR = "We couldn't delete that note. Please try again.";
const REVOKE_ERROR = "We couldn't unpair your study buddy. Please try again.";

function messageFor(error: unknown, fallback: string): string {
  if (error instanceof ApiError) return error.detail || fallback;
  return fallback;
}

export type BuddyPendingAction = "invite" | "accept" | "note" | "delete-note" | "revoke" | null;

export interface UseStudyBuddyResult {
  state: StudyBuddyState;
  invite: BuddyInviteResponse | null;
  isLoading: boolean;
  error: string | null;
  actionError: string | null;
  pendingAction: BuddyPendingAction;
  createInvite: () => Promise<BuddyInviteResponse | null>;
  acceptInvite: (inviteCode: string) => Promise<StudyBuddyState | null>;
  addNote: (body: string) => Promise<BuddyNoteView | null>;
  deleteNote: (noteId: string) => Promise<boolean>;
  revoke: () => Promise<boolean>;
  retry: () => void;
  clearActionError: () => void;
}

/** Opt-in study buddy state for the current workspace; actions fail closed. */
export function useStudyBuddy(workspaceId?: string | null): UseStudyBuddyResult {
  const [state, setState] = useState<StudyBuddyState>(EMPTY_STATE);
  const [invite, setInvite] = useState<BuddyInviteResponse | null>(null);
  const [isLoading, setIsLoading] = useState(Boolean(workspaceId));
  const [error, setError] = useState<string | null>(null);
  const [actionError, setActionError] = useState<string | null>(null);
  const [pendingAction, setPendingAction] = useState<BuddyPendingAction>(null);
  const [reloadToken, setReloadToken] = useState(0);

  useEffect(() => {
    setInvite(null);
    setActionError(null);
  }, [workspaceId]);

  useEffect(() => {
    if (!workspaceId) {
      setState(EMPTY_STATE);
      setIsLoading(false);
      setError(null);
      return;
    }
    const controller = new AbortController();
    let active = true;
    setIsLoading(true);
    setError(null);
    getStudyBuddyState(workspaceId, controller.signal)
      .then((next) => {
        if (!active) return;
        setState(next);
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

  const createInvite = useCallback(async () => {
    if (!workspaceId) return null;
    setPendingAction("invite");
    setActionError(null);
    try {
      const created = await createStudyBuddyInvite(workspaceId);
      setInvite(created);
      setReloadToken((token) => token + 1);
      return created;
    } catch (err) {
      setActionError(messageFor(err, INVITE_ERROR));
      return null;
    } finally {
      setPendingAction(null);
    }
  }, [workspaceId]);

  const acceptInvite = useCallback(
    async (inviteCode: string) => {
      if (!workspaceId) return null;
      setPendingAction("accept");
      setActionError(null);
      try {
        const next = await acceptStudyBuddyInvite(inviteCode, workspaceId);
        setInvite(null);
        setState(next);
        return next;
      } catch (err) {
        setActionError(messageFor(err, ACCEPT_ERROR));
        return null;
      } finally {
        setPendingAction(null);
      }
    },
    [workspaceId],
  );

  const addNote = useCallback(
    async (body: string) => {
      const pairId = state.pair?.id;
      if (!pairId) return null;
      setPendingAction("note");
      setActionError(null);
      try {
        const note = await addStudyBuddyNote(pairId, body);
        setState((current) => ({ ...current, notes: [...current.notes, note] }));
        return note;
      } catch (err) {
        setActionError(messageFor(err, NOTE_ERROR));
        return null;
      } finally {
        setPendingAction(null);
      }
    },
    [state.pair?.id],
  );

  const deleteNote = useCallback(
    async (noteId: string) => {
      const pairId = state.pair?.id;
      if (!pairId) return false;
      setPendingAction("delete-note");
      setActionError(null);
      try {
        await deleteStudyBuddyNote(pairId, noteId);
        setState((current) => ({
          ...current,
          notes: current.notes.filter((note) => note.id !== noteId),
        }));
        return true;
      } catch (err) {
        setActionError(messageFor(err, DELETE_NOTE_ERROR));
        return false;
      } finally {
        setPendingAction(null);
      }
    },
    [state.pair?.id],
  );

  const revoke = useCallback(async () => {
    const pairId = state.pair?.id;
    if (!pairId) return false;
    setPendingAction("revoke");
    setActionError(null);
    try {
      await revokeStudyBuddyPair(pairId);
      setInvite(null);
      setState(EMPTY_STATE);
      return true;
    } catch (err) {
      setActionError(messageFor(err, REVOKE_ERROR));
      return false;
    } finally {
      setPendingAction(null);
    }
  }, [state.pair?.id]);

  const retry = useCallback(() => setReloadToken((token) => token + 1), []);
  const clearActionError = useCallback(() => setActionError(null), []);

  return {
    state,
    invite,
    isLoading,
    error,
    actionError,
    pendingAction,
    createInvite,
    acceptInvite,
    addNote,
    deleteNote,
    revoke,
    retry,
    clearActionError,
  };
}
