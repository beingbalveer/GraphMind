/**
 * Owner-gated audit log and CMEK security API client (Enterprise 3.2).
 *
 * Mirrors `apps/api/src/schemas/security.py`. Responses never include wrapped
 * data-encryption keys, master keys, or audit content bodies.
 */

import { apiFetch } from "./apiClient";

export interface SecurityStatus {
  canManage: boolean;
  cmekAvailable: boolean;
  cmekEnabled: boolean;
}

export interface AuditLogEntry {
  id: string;
  sequence: number;
  workspaceId: string;
  actorId?: string | null;
  action: string;
  targetType?: string | null;
  targetId?: string | null;
  summary: string;
  metadata: Record<string, unknown>;
  createdAt: string;
  prevHash?: string;
  entryHash?: string;
}

export interface AuditLogListResponse {
  entries: AuditLogEntry[];
  total: number;
  limit: number;
  offset: number;
}

export interface AuditLogFilters {
  limit?: number;
  offset?: number;
  action?: string;
  actorId?: string;
  targetType?: string;
  targetId?: string;
  startDate?: string;
  endDate?: string;
}

export interface AuditVerifyResponse {
  valid: boolean;
  entriesChecked: number;
  firstInvalidSequence?: number | null;
}

export interface CmekKeyMetadata {
  keyVersion: number;
  status: string;
  provider: string;
  keyId: string;
  createdAt: string;
  retiredAt?: string | null;
}

export interface CmekConfigResponse {
  enabled: boolean;
  provider?: string | null;
  keyId?: string | null;
  currentKeyVersion?: number | null;
  available: boolean;
  availableProviders: string[];
  keys: CmekKeyMetadata[];
  updatedAt?: string | null;
}

export interface CmekConfigUpdate {
  enabled: boolean;
  provider?: string | null;
  keyId?: string | null;
}

export interface CmekRotateOptions {
  provider?: string | null;
  keyId?: string | null;
}

function workspacePath(workspaceId: string): string {
  return `/workspaces/${encodeURIComponent(workspaceId)}`;
}

export function getSecurityStatus(
  workspaceId: string,
  signal?: AbortSignal,
): Promise<SecurityStatus> {
  return apiFetch<SecurityStatus>(`${workspacePath(workspaceId)}/security/status`, {
    signal,
  });
}

export function listAuditLog(
  workspaceId: string,
  filters: AuditLogFilters = {},
): Promise<AuditLogListResponse> {
  const params = new URLSearchParams();
  if (filters.limit !== undefined) params.set("limit", String(filters.limit));
  if (filters.offset !== undefined) params.set("offset", String(filters.offset));
  if (filters.action) params.set("action", filters.action);
  if (filters.actorId) params.set("actor_id", filters.actorId);
  if (filters.targetType) params.set("target_type", filters.targetType);
  if (filters.targetId) params.set("target_id", filters.targetId);
  if (filters.startDate) params.set("start_date", filters.startDate);
  if (filters.endDate) params.set("end_date", filters.endDate);
  const query = params.toString();
  return apiFetch<AuditLogListResponse>(
    `${workspacePath(workspaceId)}/audit-log${query ? `?${query}` : ""}`,
  );
}

export function verifyAuditLog(workspaceId: string): Promise<AuditVerifyResponse> {
  return apiFetch<AuditVerifyResponse>(`${workspacePath(workspaceId)}/audit-log/verify`, {
    method: "POST",
  });
}

export function getCmekConfig(workspaceId: string): Promise<CmekConfigResponse> {
  return apiFetch<CmekConfigResponse>(`${workspacePath(workspaceId)}/security/cmek`);
}

export function updateCmekConfig(
  workspaceId: string,
  update: CmekConfigUpdate,
): Promise<CmekConfigResponse> {
  return apiFetch<CmekConfigResponse>(`${workspacePath(workspaceId)}/security/cmek`, {
    method: "PUT",
    body: JSON.stringify(update),
  });
}

export function rotateCmekKey(
  workspaceId: string,
  options: CmekRotateOptions = {},
): Promise<CmekConfigResponse> {
  return apiFetch<CmekConfigResponse>(
    `${workspacePath(workspaceId)}/security/cmek/rotate`,
    {
      method: "POST",
      body: JSON.stringify(options),
    },
  );
}
