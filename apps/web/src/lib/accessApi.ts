import { apiFetch } from "./apiClient";

export type WorkspaceRole = "viewer" | "contributor" | "editor" | "admin";
export type BranchRole = "viewer" | "contributor" | "editor";
export type SsoProtocol = "oidc" | "saml";

export interface BranchOverride {
  branchId: string;
  role: BranchRole;
  createdAt?: string | null;
}

export interface AccessResponse {
  workspaceId: string;
  userId: string;
  role: WorkspaceRole;
  permissions: string[];
  isAdmin: boolean;
  branchOverrides: BranchOverride[];
}

export interface Member {
  id: string;
  workspaceId: string;
  userId: string;
  email: string;
  fullName?: string | null;
  role: WorkspaceRole;
  isOwner: boolean;
  createdAt: string;
  branchOverrides: BranchOverride[];
}

export interface SsoProvider {
  id: string;
  workspaceId: string;
  name: string;
  protocol: SsoProtocol;
  enabled: boolean;
  issuer?: string | null;
  authorizationEndpoint?: string | null;
  tokenEndpoint?: string | null;
  jwksUri?: string | null;
  clientId?: string | null;
  hasClientSecret: boolean;
  scopes?: string | null;
  ssoUrl?: string | null;
  entityId?: string | null;
  spEntityId?: string | null;
  certificate?: string | null;
  emailClaim?: string | null;
  nameClaim?: string | null;
  groupsClaim?: string | null;
  emailVerifiedClaim?: string | null;
  emailAttribute?: string | null;
  nameAttribute?: string | null;
  groupsAttribute?: string | null;
  allowedDomains: string[];
  defaultRole: BranchRole;
  groupRoleMap: Record<string, BranchRole>;
  callbackUrl: string;
  createdAt: string;
  updatedAt: string;
}

export interface SsoProviderInput {
  name: string;
  protocol: SsoProtocol;
  enabled?: boolean;
  issuer?: string;
  authorizationEndpoint?: string;
  tokenEndpoint?: string;
  jwksUri?: string;
  clientId?: string;
  clientSecret?: string;
  scopes?: string;
  ssoUrl?: string;
  entityId?: string;
  spEntityId?: string;
  certificate?: string;
  emailClaim?: string;
  nameClaim?: string;
  groupsClaim?: string;
  emailVerifiedClaim?: string;
  emailAttribute?: string;
  nameAttribute?: string;
  groupsAttribute?: string;
  allowedDomains: string[];
  defaultRole: BranchRole;
  groupRoleMap?: Record<string, BranchRole>;
}

export interface SsoDiscoveryProvider {
  providerId: string;
  name: string;
  protocol: SsoProtocol;
  startUrl: string;
}

export interface SsoDiscoveryResponse {
  domain: string;
  provider?: SsoDiscoveryProvider | null;
  providers: SsoDiscoveryProvider[];
}

const wsPath = (workspaceId: string) =>
  `/workspaces/${encodeURIComponent(workspaceId)}`;

export function buildSsoStartUrl(startUrl: string, nextPath: string): string {
  const safeNext =
    nextPath.startsWith("/") &&
    !nextPath.startsWith("//") &&
    !nextPath.includes("\\")
      ? nextPath
      : "/";
  return `${startUrl}?next=${encodeURIComponent(safeNext)}`;
}

export const accessApi = {
  getAccess: (workspaceId: string) =>
    apiFetch<AccessResponse>(`${wsPath(workspaceId)}/access`),
  listMembers: (workspaceId: string) =>
    apiFetch<Member[]>(`${wsPath(workspaceId)}/members`),
  addMember: (workspaceId: string, email: string, role: WorkspaceRole) =>
    apiFetch<Member>(`${wsPath(workspaceId)}/members`, {
      method: "POST",
      body: JSON.stringify({ email, role }),
    }),
  updateMemberRole: (workspaceId: string, memberId: string, role: WorkspaceRole) =>
    apiFetch<Member>(
      `${wsPath(workspaceId)}/members/${encodeURIComponent(memberId)}`,
      { method: "PATCH", body: JSON.stringify({ role }) },
    ),
  removeMember: (workspaceId: string, memberId: string) =>
    apiFetch<void>(
      `${wsPath(workspaceId)}/members/${encodeURIComponent(memberId)}`,
      { method: "DELETE" },
    ),
  setBranchOverride: (
    workspaceId: string,
    memberId: string,
    branchId: string,
    role: BranchRole,
  ) =>
    apiFetch<BranchOverride>(
      `${wsPath(workspaceId)}/members/${encodeURIComponent(memberId)}/branches/${encodeURIComponent(branchId)}`,
      { method: "PUT", body: JSON.stringify({ role }) },
    ),
  deleteBranchOverride: (workspaceId: string, memberId: string, branchId: string) =>
    apiFetch<void>(
      `${wsPath(workspaceId)}/members/${encodeURIComponent(memberId)}/branches/${encodeURIComponent(branchId)}`,
      { method: "DELETE" },
    ),
  listSsoProviders: (workspaceId: string) =>
    apiFetch<SsoProvider[]>(`${wsPath(workspaceId)}/sso/providers`),
  createSsoProvider: (workspaceId: string, input: SsoProviderInput) =>
    apiFetch<SsoProvider>(`${wsPath(workspaceId)}/sso/providers`, {
      method: "POST",
      body: JSON.stringify(input),
    }),
  updateSsoProvider: (
    workspaceId: string,
    providerId: string,
    input: Partial<SsoProviderInput>,
  ) =>
    apiFetch<SsoProvider>(
      `${wsPath(workspaceId)}/sso/providers/${encodeURIComponent(providerId)}`,
      { method: "PATCH", body: JSON.stringify(input) },
    ),
  deleteSsoProvider: (workspaceId: string, providerId: string) =>
    apiFetch<void>(
      `${wsPath(workspaceId)}/sso/providers/${encodeURIComponent(providerId)}`,
      { method: "DELETE" },
    ),
  discoverSso: (email: string) =>
    apiFetch<SsoDiscoveryResponse>(
      `/auth/sso/discover?email=${encodeURIComponent(email)}`,
    ),
};
