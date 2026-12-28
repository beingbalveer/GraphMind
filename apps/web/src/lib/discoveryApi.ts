/**
 * @/lib/discoveryApi.ts — Smart Discovery clients (BD-112).
 *
 * Wraps the workspace-scoped discovery endpoints:
 * - related-concept ghost suggestions + accept-to-create,
 * - owner-scoped cross-workspace concept/title matches,
 * - honest web-grounded `[Web Source]` enrichment.
 *
 * Every navigation link is constructed through `@/lib/urls` helpers.
 */

import { apiFetch } from "./apiClient";
import { buildCanvasUrl, buildWorkspaceUrl } from "./urls";
import type { GraphSnapshotNode } from "./workspaceApi";

export interface RelatedConceptSuggestion {
  id: string;
  conceptId?: string | null;
  name: string;
  description: string;
  domain?: string | null;
  source: "catalog" | "workspace";
  similarityScore: number;
  suggestedPrompt: string;
  rationale?: string | null;
}

export interface RelatedConceptsResponse {
  workspaceId: string;
  nodeId: string;
  available: boolean;
  reason?: string | null;
  suggestions: RelatedConceptSuggestion[];
}

export interface AcceptRelatedConceptResponse {
  node: GraphSnapshotNode;
  suggestionId: string;
  conceptName: string;
}

export interface CrossWorkspaceMatch {
  workspaceId: string;
  workspaceName: string;
  conceptName: string;
  matchType: "concept" | "title";
  nodeId?: string | null;
  chatId?: string | null;
}

export interface CrossWorkspaceResponse {
  workspaceId: string;
  query?: string | null;
  matches: CrossWorkspaceMatch[];
}

export interface WebSourceReference {
  title: string;
  url: string;
  snippet: string;
}

export interface EnrichNodeResponse {
  workspaceId: string;
  sourceNodeId: string;
  node: GraphSnapshotNode;
  sources: WebSourceReference[];
  provider: string;
  searchedAt?: string | null;
}

export async function getRelatedConcepts(
  workspaceId: string,
  nodeId: string,
  limit = 5,
  signal?: AbortSignal
): Promise<RelatedConceptsResponse> {
  const params = new URLSearchParams({
    node_id: nodeId,
    limit: String(limit),
  });
  return apiFetch<RelatedConceptsResponse>(
    `/workspaces/${encodeURIComponent(workspaceId)}/discovery/related?${params.toString()}`,
    { signal }
  );
}

export async function acceptRelatedConcept(
  workspaceId: string,
  nodeId: string,
  suggestionId: string
): Promise<AcceptRelatedConceptResponse> {
  return apiFetch<AcceptRelatedConceptResponse>(
    `/workspaces/${encodeURIComponent(workspaceId)}/discovery/related/accept`,
    {
      method: "POST",
      body: JSON.stringify({ nodeId, suggestionId }),
    }
  );
}

export async function getCrossWorkspaceMatches(
  workspaceId: string,
  nodeId: string,
  signal?: AbortSignal
): Promise<CrossWorkspaceResponse> {
  const params = new URLSearchParams({ node_id: nodeId });
  return apiFetch<CrossWorkspaceResponse>(
    `/workspaces/${encodeURIComponent(workspaceId)}/discovery/cross-workspace?${params.toString()}`,
    { signal }
  );
}

export async function enrichNode(
  workspaceId: string,
  nodeId: string
): Promise<EnrichNodeResponse> {
  return apiFetch<EnrichNodeResponse>(
    `/workspaces/${encodeURIComponent(workspaceId)}/discovery/enrich`,
    {
      method: "POST",
      body: JSON.stringify({ nodeId }),
    }
  );
}

/** Canonical link to the matched concept/node in the other owned workspace. */
export function crossWorkspaceMatchUrl(match: CrossWorkspaceMatch): string {
  if (match.chatId) {
    return buildCanvasUrl(
      match.workspaceId,
      match.chatId,
      match.nodeId ? { node: match.nodeId } : undefined
    );
  }
  return buildWorkspaceUrl(match.workspaceId);
}
