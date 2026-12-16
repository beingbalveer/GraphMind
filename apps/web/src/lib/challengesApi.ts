/**
 * @/lib/challengesApi.ts — Weekly learning challenges boundary (§8.3).
 *
 * Challenges are seeded platform-wide; joining forks the starter roadmap and
 * progress persists a badge on completion.
 */

import { apiFetch } from "./apiClient";

export type ChallengeWindowStatus = "upcoming" | "active" | "ended";

export interface WeeklyChallengeBadge {
  key: string;
  label: string;
  earnedAt: string;
}

export interface WeeklyChallengeView {
  id: string;
  weekKey: string;
  title: string;
  summary: string;
  starterTemplateId: string;
  starterSnapshotVersion: string;
  targetCompletions: number;
  startsAt: string;
  endsAt: string;
  windowStatus: ChallengeWindowStatus;
  joined: boolean;
  completedCount: number;
  completedAt: string | null;
  workspaceId: string | null;
  badge: WeeklyChallengeBadge | null;
}

export interface WeeklyChallengeList {
  items: WeeklyChallengeView[];
}

export function listWeeklyChallenges(
  signal?: AbortSignal,
): Promise<WeeklyChallengeList> {
  return apiFetch<WeeklyChallengeList>("/weekly-challenges", { signal });
}

export function getWeeklyChallenge(
  challengeId: string,
  signal?: AbortSignal,
): Promise<WeeklyChallengeView> {
  return apiFetch<WeeklyChallengeView>(
    `/weekly-challenges/${encodeURIComponent(challengeId)}`,
    { signal },
  );
}

export function joinWeeklyChallenge(
  challengeId: string,
  workspaceId?: string | null,
): Promise<WeeklyChallengeView> {
  return apiFetch<WeeklyChallengeView>(
    `/weekly-challenges/${encodeURIComponent(challengeId)}/join`,
    {
      method: "POST",
      body: JSON.stringify(workspaceId ? { workspaceId } : {}),
    },
  );
}
