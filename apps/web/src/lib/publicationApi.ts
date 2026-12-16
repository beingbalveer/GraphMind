/**
 * @/lib/publicationApi.ts — Owner-only public gallery publication boundary (§8.1).
 *
 * Wraps the authenticated `GET/POST/DELETE /api/v1/workspaces/{id}/publication`
 * routes. Publishing is explicit opt-in: only the workspace owner may mutate a
 * listing, and the server freezes an author-safe label that never contains an
 * email, user id, or workspace id.
 */

import { apiFetch } from "./apiClient";
import type { PublicRoadmapLevel } from "./publicCatalogApi";

export interface RoadmapPublicationState {
  published: boolean;
  templateId: string | null;
  slug: string | null;
  snapshotVersion: string | null;
  authorLabel: string | null;
  title: string | null;
  summary: string | null;
  category: string | null;
  level: PublicRoadmapLevel | null;
  tags: string[];
  topicCount: number | null;
  publishedAt: string | null;
  unpublishedAt: string | null;
}

export interface RoadmapPublicationRequest {
  slug: string;
  snapshotVersion?: string | null;
  category: string;
  level?: PublicRoadmapLevel | null;
  summary?: string | null;
  tags?: string[];
}

const publicationPath = (workspaceId: string) =>
  `/workspaces/${encodeURIComponent(workspaceId)}/publication`;

export function getPublicationState(
  workspaceId: string,
  signal?: AbortSignal,
): Promise<RoadmapPublicationState> {
  return apiFetch<RoadmapPublicationState>(publicationPath(workspaceId), { signal });
}

export function publishRoadmap(
  workspaceId: string,
  request: RoadmapPublicationRequest,
): Promise<RoadmapPublicationState> {
  return apiFetch<RoadmapPublicationState>(publicationPath(workspaceId), {
    method: "POST",
    body: JSON.stringify(request),
  });
}

export function unpublishRoadmap(
  workspaceId: string,
): Promise<RoadmapPublicationState> {
  return apiFetch<RoadmapPublicationState>(publicationPath(workspaceId), {
    method: "DELETE",
  });
}
