/**
 * @/lib/studyBuddyApi.ts — Opt-in study buddy pairing boundary (§8.2).
 *
 * Pairs are revocable and content-free: signals carry only a topic title plus
 * exploration metadata, and notes are visible only while the pair is active.
 */

import { apiFetch } from "./apiClient";

export type BuddyPairStatus = "pending" | "active" | "revoked";
export type BuddyRole = "requester" | "partner";
export type BuddySignalStatus = "not_started" | "in_progress" | "completed";

export interface BuddyInviteResponse {
  pairId: string;
  inviteCode: string;
  status: BuddyPairStatus;
  expiresAt: string;
  createdAt: string;
}

export interface BuddyPairView {
  id: string;
  status: BuddyPairStatus;
  role: BuddyRole;
  createdAt: string;
  acceptedAt: string | null;
}

export interface BuddySignal {
  title: string;
  status: BuddySignalStatus;
  sessionCount: number;
  lastExploredAt: string | null;
  alsoInYourRoadmap: boolean;
}

export interface BuddyNoteView {
  id: string;
  body: string;
  mine: boolean;
  createdAt: string;
}

export interface StudyBuddyState {
  pair: BuddyPairView | null;
  signals: BuddySignal[];
  notes: BuddyNoteView[];
}

const workspaceBuddyPath = (workspaceId: string) =>
  `/workspaces/${encodeURIComponent(workspaceId)}/study-buddy`;

export function getStudyBuddyState(
  workspaceId: string,
  signal?: AbortSignal,
): Promise<StudyBuddyState> {
  return apiFetch<StudyBuddyState>(workspaceBuddyPath(workspaceId), { signal });
}

export function createStudyBuddyInvite(
  workspaceId: string,
): Promise<BuddyInviteResponse> {
  return apiFetch<BuddyInviteResponse>(`${workspaceBuddyPath(workspaceId)}/invite`, {
    method: "POST",
  });
}

export function acceptStudyBuddyInvite(
  inviteCode: string,
  workspaceId: string,
): Promise<StudyBuddyState> {
  return apiFetch<StudyBuddyState>("/study-buddies/accept", {
    method: "POST",
    body: JSON.stringify({ inviteCode, workspaceId }),
  });
}

export function addStudyBuddyNote(
  pairId: string,
  body: string,
): Promise<BuddyNoteView> {
  return apiFetch<BuddyNoteView>(
    `/study-buddies/${encodeURIComponent(pairId)}/notes`,
    { method: "POST", body: JSON.stringify({ body }) },
  );
}

export function deleteStudyBuddyNote(
  pairId: string,
  noteId: string,
): Promise<null> {
  return apiFetch<null>(
    `/study-buddies/${encodeURIComponent(pairId)}/notes/${encodeURIComponent(noteId)}`,
    { method: "DELETE" },
  );
}

export function revokeStudyBuddyPair(pairId: string): Promise<null> {
  return apiFetch<null>(`/study-buddies/${encodeURIComponent(pairId)}`, {
    method: "DELETE",
  });
}
