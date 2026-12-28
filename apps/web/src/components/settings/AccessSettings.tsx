"use client";

import { useCallback, useEffect, useMemo, useState } from "react";
import { Plus, Trash2 } from "lucide-react";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { ConfirmDialog } from "@/components/ui/confirm-dialog";
import { InlineFeedback } from "@/components/ui/feedback";
import { Input } from "@/components/ui/input";
import { Modal, ModalBody, ModalFooter, ModalHeader } from "@/components/ui/modal";
import {
  Select,
  SelectContent,
  SelectItem,
  SelectTrigger,
  SelectValue,
} from "@/components/ui/select";
import { Switch } from "@/components/ui/switch";
import { Textarea } from "@/components/ui/textarea";
import {
  accessApi,
  type AccessResponse,
  type BranchRole,
  type Member,
  type SsoProtocol,
  type SsoProvider,
  type SsoProviderInput,
  type WorkspaceRole,
} from "@/lib/accessApi";

const WORKSPACE_ROLES: WorkspaceRole[] = ["viewer", "contributor", "editor", "admin"];
const BRANCH_ROLES: BranchRole[] = ["viewer", "contributor", "editor"];

export interface AccessSettingsProps {
  workspaceId?: string;
}

interface ProviderFormState {
  protocol: SsoProtocol;
  name: string;
  enabled: boolean;
  allowedDomains: string;
  defaultRole: BranchRole;
  groupRoleMap: string;
  issuer: string;
  authorizationEndpoint: string;
  tokenEndpoint: string;
  jwksUri: string;
  clientId: string;
  clientSecret: string;
  scopes: string;
  ssoUrl: string;
  entityId: string;
  spEntityId: string;
  certificate: string;
  emailClaim: string;
  nameClaim: string;
  groupsClaim: string;
  emailVerifiedClaim: string;
}

const EMPTY_FORM: ProviderFormState = {
  protocol: "oidc",
  name: "",
  enabled: true,
  allowedDomains: "",
  defaultRole: "viewer",
  groupRoleMap: "",
  issuer: "",
  authorizationEndpoint: "",
  tokenEndpoint: "",
  jwksUri: "",
  clientId: "",
  clientSecret: "",
  scopes: "openid email profile",
  ssoUrl: "",
  entityId: "",
  spEntityId: "",
  certificate: "",
  emailClaim: "",
  nameClaim: "",
  groupsClaim: "",
  emailVerifiedClaim: "",
};

function errorText(error: unknown): string {
  if (error && typeof error === "object") {
    const detail = (error as { detail?: unknown }).detail;
    if (typeof detail === "string" && detail) return detail;
    const message = (error as { message?: unknown }).message;
    if (typeof message === "string" && message) return message;
  }
  return "The request could not be completed. Please try again.";
}

function mapToText(map: Record<string, string>): string {
  return Object.entries(map)
    .map(([group, role]) => `${group}: ${role}`)
    .join("\n");
}

function parseGroupMap(text: string): Record<string, BranchRole> {
  const result: Record<string, BranchRole> = {};
  for (const rawLine of text.split(/[\n,]+/)) {
    const line = rawLine.trim();
    if (!line) continue;
    const match = line.match(/^([^:=]+)[:=]\s*(viewer|contributor|editor)$/i);
    if (!match) {
      throw new Error(
        "Group role mappings must use lines like 'engineers: editor' with viewer, contributor, or editor.",
      );
    }
    result[match[1].trim()] = match[2].toLowerCase() as BranchRole;
  }
  return result;
}

function formFromProvider(provider: SsoProvider): ProviderFormState {
  return {
    protocol: provider.protocol,
    name: provider.name,
    enabled: provider.enabled,
    allowedDomains: provider.allowedDomains.join(", "),
    defaultRole: provider.defaultRole,
    groupRoleMap: mapToText(provider.groupRoleMap || {}),
    issuer: provider.issuer || "",
    authorizationEndpoint: provider.authorizationEndpoint || "",
    tokenEndpoint: provider.tokenEndpoint || "",
    jwksUri: provider.jwksUri || "",
    clientId: provider.clientId || "",
    clientSecret: "",
    scopes: provider.scopes || "openid email profile",
    ssoUrl: provider.ssoUrl || "",
    entityId: provider.entityId || "",
    spEntityId: provider.spEntityId || "",
    certificate: provider.certificate || "",
    emailClaim: provider.emailClaim || provider.emailAttribute || "",
    nameClaim: provider.nameClaim || provider.nameAttribute || "",
    groupsClaim: provider.groupsClaim || provider.groupsAttribute || "",
    emailVerifiedClaim: provider.emailVerifiedClaim || "",
  };
}

function inputFromForm(form: ProviderFormState, editing: SsoProvider | null): SsoProviderInput {
  const domains = form.allowedDomains
    .split(/[,\s]+/)
    .map((item) => item.trim())
    .filter(Boolean);
  if (domains.length === 0) {
    throw new Error("Add at least one allowed email domain.");
  }
  if (!form.name.trim()) {
    throw new Error("Provider name is required.");
  }
  const input: SsoProviderInput = {
    name: form.name.trim(),
    protocol: form.protocol,
    enabled: form.enabled,
    allowedDomains: domains,
    defaultRole: form.defaultRole,
    groupRoleMap: parseGroupMap(form.groupRoleMap),
  };
  if (form.protocol === "oidc") {
    input.issuer = form.issuer.trim();
    input.authorizationEndpoint = form.authorizationEndpoint.trim();
    input.tokenEndpoint = form.tokenEndpoint.trim();
    input.jwksUri = form.jwksUri.trim();
    input.clientId = form.clientId.trim();
    input.scopes = form.scopes.trim() || "openid email profile";
    if (form.emailClaim.trim()) input.emailClaim = form.emailClaim.trim();
    if (form.nameClaim.trim()) input.nameClaim = form.nameClaim.trim();
    if (form.groupsClaim.trim()) input.groupsClaim = form.groupsClaim.trim();
    if (form.emailVerifiedClaim.trim()) {
      input.emailVerifiedClaim = form.emailVerifiedClaim.trim();
    }
    if (form.clientSecret.trim()) {
      input.clientSecret = form.clientSecret.trim();
    } else if (!editing) {
      input.clientSecret = "";
    }
  } else {
    input.ssoUrl = form.ssoUrl.trim();
    input.entityId = form.entityId.trim();
    if (form.spEntityId.trim()) input.spEntityId = form.spEntityId.trim();
    input.certificate = form.certificate.trim();
    if (form.emailClaim.trim()) input.emailAttribute = form.emailClaim.trim();
    if (form.nameClaim.trim()) input.nameAttribute = form.nameClaim.trim();
    if (form.groupsClaim.trim()) input.groupsAttribute = form.groupsClaim.trim();
  }
  return input;
}

export function AccessSettings({ workspaceId }: AccessSettingsProps) {
  const [loading, setLoading] = useState(Boolean(workspaceId));
  const [error, setError] = useState<string | null>(null);
  const [access, setAccess] = useState<AccessResponse | null>(null);
  const [members, setMembers] = useState<Member[]>([]);
  const [providers, setProviders] = useState<SsoProvider[]>([]);
  const [notice, setNotice] = useState<string | null>(null);
  const [actionError, setActionError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  const [memberEmail, setMemberEmail] = useState("");
  const [memberRole, setMemberRole] = useState<WorkspaceRole>("viewer");
  const [branchMemberId, setBranchMemberId] = useState("");
  const [branchNodeId, setBranchNodeId] = useState("");
  const [branchRole, setBranchRole] = useState<BranchRole>("viewer");
  const [memberToRemove, setMemberToRemove] = useState<Member | null>(null);
  const [providerToDelete, setProviderToDelete] = useState<SsoProvider | null>(null);

  const [providerModalOpen, setProviderModalOpen] = useState(false);
  const [editingProvider, setEditingProvider] = useState<SsoProvider | null>(null);
  const [form, setForm] = useState<ProviderFormState>(EMPTY_FORM);
  const [formError, setFormError] = useState<string | null>(null);
  const [savingProvider, setSavingProvider] = useState(false);

  const refresh = useCallback(async () => {
    if (!workspaceId) return;
    const accessResponse = await accessApi.getAccess(workspaceId);
    setAccess(accessResponse);
    if (accessResponse.isAdmin) {
      const [memberList, providerList] = await Promise.all([
        accessApi.listMembers(workspaceId),
        accessApi.listSsoProviders(workspaceId),
      ]);
      setMembers(memberList);
      setProviders(providerList);
      setBranchMemberId((current) =>
        current || (memberList[0]?.id ?? ""),
      );
    } else {
      setMembers([]);
      setProviders([]);
    }
  }, [workspaceId]);

  useEffect(() => {
    let cancelled = false;
    if (!workspaceId) {
      setLoading(false);
      setAccess(null);
      return;
    }
    setLoading(true);
    setError(null);
    void (async () => {
      try {
        const accessResponse = await accessApi.getAccess(workspaceId);
        if (cancelled) return;
        setAccess(accessResponse);
        if (accessResponse.isAdmin) {
          const [memberList, providerList] = await Promise.all([
            accessApi.listMembers(workspaceId),
            accessApi.listSsoProviders(workspaceId),
          ]);
          if (cancelled) return;
          setMembers(memberList);
          setProviders(providerList);
          setBranchMemberId(memberList[0]?.id ?? "");
        }
      } catch (err) {
        if (!cancelled) setError(errorText(err));
      } finally {
        if (!cancelled) setLoading(false);
      }
    })();
    return () => {
      cancelled = true;
    };
  }, [workspaceId]);

  const sortedMembers = useMemo(
    () => [...members].sort((a, b) => Number(b.isOwner) - Number(a.isOwner)),
    [members],
  );

  const runAction = async (action: () => Promise<void>, successMessage: string) => {
    setBusy(true);
    setActionError(null);
    setNotice(null);
    try {
      await action();
      await refresh();
      setNotice(successMessage);
    } catch (err) {
      setActionError(errorText(err));
    } finally {
      setBusy(false);
    }
  };

  const submitMember = async (event: React.FormEvent) => {
    event.preventDefault();
    if (!workspaceId) return;
    if (!memberEmail.trim()) {
      setActionError("Enter the email address of an existing account.");
      return;
    }
    await runAction(async () => {
      await accessApi.addMember(workspaceId, memberEmail.trim(), memberRole);
      setMemberEmail("");
      setMemberRole("viewer");
    }, "Member added.");
  };

  const changeRole = async (member: Member, role: WorkspaceRole) => {
    if (!workspaceId) return;
    await runAction(
      async () => {
        await accessApi.updateMemberRole(workspaceId, member.id, role);
      },
      `Role updated for ${member.email}.`,
    );
  };

  const confirmRemoveMember = async () => {
    if (!workspaceId || !memberToRemove) return;
    const target = memberToRemove;
    await runAction(async () => {
      await accessApi.removeMember(workspaceId, target.id);
    }, `Removed ${target.email}.`);
  };

  const submitBranchOverride = async (event: React.FormEvent) => {
    event.preventDefault();
    if (!workspaceId) return;
    if (!branchMemberId) {
      setActionError("Choose a member for the branch override.");
      return;
    }
    if (!branchNodeId.trim()) {
      setActionError("Enter the branch node ID to scope this override.");
      return;
    }
    await runAction(async () => {
      await accessApi.setBranchOverride(
        workspaceId,
        branchMemberId,
        branchNodeId.trim(),
        branchRole,
      );
      setBranchNodeId("");
    }, "Branch override saved.");
  };

  const removeBranchOverride = async (member: Member, branchId: string) => {
    if (!workspaceId) return;
    await runAction(async () => {
      await accessApi.deleteBranchOverride(workspaceId, member.id, branchId);
    }, "Branch override removed.");
  };

  const openCreateProvider = () => {
    setEditingProvider(null);
    setForm(EMPTY_FORM);
    setFormError(null);
    setProviderModalOpen(true);
  };

  const openEditProvider = (provider: SsoProvider) => {
    setEditingProvider(provider);
    setForm(formFromProvider(provider));
    setFormError(null);
    setProviderModalOpen(true);
  };

  const submitProvider = async (event: React.FormEvent) => {
    event.preventDefault();
    if (!workspaceId) return;
    setFormError(null);
    setSavingProvider(true);
    try {
      const input = inputFromForm(form, editingProvider);
      if (editingProvider) {
        await accessApi.updateSsoProvider(workspaceId, editingProvider.id, input);
        setNotice(`SSO provider ${input.name} updated.`);
      } else {
        await accessApi.createSsoProvider(workspaceId, input);
        setNotice(`SSO provider ${input.name} added.`);
      }
      setProviderModalOpen(false);
      await refresh();
    } catch (err) {
      setFormError(errorText(err));
    } finally {
      setSavingProvider(false);
    }
  };

  const toggleProvider = async (provider: SsoProvider) => {
    if (!workspaceId) return;
    await runAction(
      async () => {
        await accessApi.updateSsoProvider(workspaceId, provider.id, {
          enabled: !provider.enabled,
        });
      },
      provider.enabled ? `${provider.name} disabled.` : `${provider.name} enabled.`,
    );
  };

  const confirmDeleteProvider = async () => {
    if (!workspaceId || !providerToDelete) return;
    const target = providerToDelete;
    await runAction(
      async () => {
        await accessApi.deleteSsoProvider(workspaceId, target.id);
      },
      `${target.name} deleted.`,
    );
  };

  if (!workspaceId) {
    return (
      <p className="text-sm text-foreground-muted">
        Select a workspace to view access settings.
      </p>
    );
  }

  if (loading) {
    return (
      <p role="status" className="text-sm text-foreground-muted">
        Loading access settings…
      </p>
    );
  }

  if (error && !access) {
    return (
      <InlineFeedback tone="destructive" title="Access settings unavailable">
        {error}
      </InlineFeedback>
    );
  }

  if (!access) return null;

  if (!access.isAdmin) {
    return (
      <div className="max-w-2xl space-y-4">
        <section className="space-y-1">
          <h2 className="text-sm font-medium text-foreground">Your access</h2>
          <p className="text-sm text-foreground-muted">
            Only workspace admins can manage members, branch overrides, and SSO providers.
          </p>
        </section>
        <div className="flex flex-wrap items-center gap-2 border-y border-border py-4">
          <span className="text-sm text-foreground-muted">Workspace role</span>
          <Badge variant="secondary">{access.role}</Badge>
          <span className="w-full text-xs text-foreground-muted">
            Permissions: {access.permissions.join(", ")}
          </span>
        </div>
      </div>
    );
  }

  return (
    <div className="max-w-3xl space-y-8">
      {(actionError || notice || error) && (
        <div className="space-y-2">
          {(actionError || error) && (
            <InlineFeedback tone="destructive" title="Action failed">
              {actionError || error}
            </InlineFeedback>
          )}
          {notice && !actionError && (
            <InlineFeedback tone="success" title="Saved">
              {notice}
            </InlineFeedback>
          )}
        </div>
      )}

      <section className="space-y-3" aria-label="Workspace members">
        <div>
          <h2 className="text-sm font-medium text-foreground">Members and roles</h2>
          <p className="text-sm text-foreground-muted">
            Assign Viewer, Contributor, Editor, or Admin access to existing accounts.
          </p>
        </div>
        <div className="border-y border-border divide-y divide-border">
          {sortedMembers.map((member) => (
            <div key={member.id} className="space-y-3 py-4">
              <div className="flex flex-col gap-3 sm:flex-row sm:items-center sm:justify-between">
                <div className="min-w-0">
                  <p className="truncate text-sm font-medium text-foreground">
                    {member.fullName || member.email}
                  </p>
                  <p className="truncate text-xs text-foreground-muted">{member.email}</p>
                </div>
                <div className="flex flex-wrap items-center gap-2">
                  {member.isOwner ? (
                    <Badge variant="secondary">Owner · admin</Badge>
                  ) : (
                    <Select
                      value={member.role}
                      onValueChange={(value) =>
                        void changeRole(member, value as WorkspaceRole)
                      }
                      disabled={busy}
                    >
                      <SelectTrigger aria-label={`Role for ${member.email}`}>
                        <SelectValue />
                      </SelectTrigger>
                      <SelectContent>
                        {WORKSPACE_ROLES.map((role) => (
                          <SelectItem key={role} value={role}>
                            {role}
                          </SelectItem>
                        ))}
                      </SelectContent>
                    </Select>
                  )}
                  {!member.isOwner && (
                    <Button
                      type="button"
                      variant="ghost"
                      size="sm"
                      disabled={busy}
                      aria-label={`Remove ${member.email}`}
                      onClick={() => setMemberToRemove(member)}
                    >
                      <Trash2 />
                      Remove
                    </Button>
                  )}
                </div>
              </div>
              {member.branchOverrides.length > 0 && (
                <div className="flex flex-wrap gap-2">
                  {member.branchOverrides.map((override) => (
                    <div
                      key={override.branchId}
                      className="flex items-center gap-1 rounded-lg border border-border bg-surface px-2 py-1"
                    >
                      <Badge variant="outline">
                        Branch {override.branchId} · {override.role}
                      </Badge>
                      <Button
                        type="button"
                        variant="ghost"
                        size="xs"
                        disabled={busy}
                        aria-label={`Remove branch override for ${member.email} on ${override.branchId}`}
                        onClick={() => void removeBranchOverride(member, override.branchId)}
                      >
                        Remove
                      </Button>
                    </div>
                  ))}
                </div>
              )}
            </div>
          ))}
        </div>

        <form onSubmit={(event) => void submitMember(event)} className="space-y-3 border-b border-border pb-4">
          <h3 className="text-sm font-medium text-foreground">Add member</h3>
          <div className="grid gap-3 sm:grid-cols-[minmax(0,1fr)_auto_auto] sm:items-end">
            <div className="space-y-1">
              <label htmlFor="access-member-email" className="block text-xs font-medium text-foreground">
                Member email
              </label>
              <Input
                id="access-member-email"
                type="email"
                value={memberEmail}
                onChange={(event) => setMemberEmail(event.target.value)}
                placeholder="teammate@example.com"
              />
            </div>
            <div className="space-y-1">
              <label htmlFor="access-member-role" className="block text-xs font-medium text-foreground">
                Member role
              </label>
              <Select
                value={memberRole}
                onValueChange={(value) => setMemberRole(value as WorkspaceRole)}
              >
                <SelectTrigger id="access-member-role" aria-label="Member role">
                  <SelectValue />
                </SelectTrigger>
                <SelectContent>
                  {WORKSPACE_ROLES.map((role) => (
                    <SelectItem key={role} value={role}>
                      {role}
                    </SelectItem>
                  ))}
                </SelectContent>
              </Select>
            </div>
            <Button type="submit" disabled={busy} loading={busy} loadingLabel="Adding member">
              <Plus />
              Add member
            </Button>
          </div>
        </form>

        <form onSubmit={(event) => void submitBranchOverride(event)} className="space-y-3">
          <h3 className="text-sm font-medium text-foreground">Branch overrides</h3>
          <p className="text-sm text-foreground-muted">
            Scope a Viewer, Contributor, or Editor override to a branch subtree. Overrides never grant admin access.
          </p>
          <div className="grid gap-3 sm:grid-cols-4 sm:items-end">
            <div className="space-y-1">
              <label htmlFor="access-branch-member" className="block text-xs font-medium text-foreground">
                Branch override member
              </label>
              <Select value={branchMemberId} onValueChange={(value) => setBranchMemberId(value as string)}>
                <SelectTrigger id="access-branch-member" aria-label="Branch override member">
                  <SelectValue />
                </SelectTrigger>
                <SelectContent>
                  {sortedMembers.map((member) => (
                    <SelectItem key={member.id} value={member.id}>
                      {member.email}
                    </SelectItem>
                  ))}
                </SelectContent>
              </Select>
            </div>
            <div className="space-y-1">
              <label htmlFor="access-branch-node" className="block text-xs font-medium text-foreground">
                Branch node ID
              </label>
              <Input
                id="access-branch-node"
                value={branchNodeId}
                onChange={(event) => setBranchNodeId(event.target.value)}
                placeholder="node_…"
              />
            </div>
            <div className="space-y-1">
              <label htmlFor="access-branch-role" className="block text-xs font-medium text-foreground">
                Branch override role
              </label>
              <Select
                value={branchRole}
                onValueChange={(value) => setBranchRole(value as BranchRole)}
              >
                <SelectTrigger id="access-branch-role" aria-label="Branch override role">
                  <SelectValue />
                </SelectTrigger>
                <SelectContent>
                  {BRANCH_ROLES.map((role) => (
                    <SelectItem key={role} value={role}>
                      {role}
                    </SelectItem>
                  ))}
                </SelectContent>
              </Select>
            </div>
            <Button type="submit" variant="outline" disabled={busy || !branchMemberId}>
              Save override
            </Button>
          </div>
        </form>
      </section>

      <section className="space-y-3" aria-label="Single sign-on providers">
        <div className="flex flex-col gap-3 sm:flex-row sm:items-center sm:justify-between">
          <div>
            <h2 className="text-sm font-medium text-foreground">Single sign-on providers</h2>
            <p className="text-sm text-foreground-muted">
              Configure OIDC or SAML 2.0 sign-in with just-in-time provisioning and domain discovery.
            </p>
          </div>
          <Button type="button" onClick={openCreateProvider} disabled={busy}>
            <Plus />
            Add SSO provider
          </Button>
        </div>
        {providers.length === 0 ? (
          <p className="border-y border-border py-4 text-sm text-foreground-muted">
            No SSO providers configured for this workspace.
          </p>
        ) : (
          <div className="space-y-3 border-y border-border py-4">
            {providers.map((provider) => (
              <div key={provider.id} className="rounded-xl border border-border p-4">
                <div className="flex flex-col gap-3 sm:flex-row sm:items-start sm:justify-between">
                  <div className="min-w-0 space-y-1">
                    <div className="flex flex-wrap items-center gap-2">
                      <p className="text-sm font-medium text-foreground">{provider.name}</p>
                      <Badge variant="outline">{provider.protocol.toUpperCase()}</Badge>
                      <Badge variant={provider.enabled ? "success" : "secondary"}>
                        {provider.enabled ? "Enabled" : "Disabled"}
                      </Badge>
                      {provider.hasClientSecret && (
                        <Badge variant="secondary">Client secret saved</Badge>
                      )}
                    </div>
                    <p className="text-xs text-foreground-muted">
                      Domains: {provider.allowedDomains.join(", ")} · Default role: {provider.defaultRole}
                    </p>
                    <p className="break-all font-mono text-2xs text-foreground-muted">
                      Callback URL: {provider.callbackUrl}
                    </p>
                  </div>
                  <div className="flex shrink-0 flex-wrap gap-2">
                    <Button
                      type="button"
                      variant="outline"
                      size="sm"
                      onClick={() => openEditProvider(provider)}
                      disabled={busy}
                    >
                      Edit
                    </Button>
                    <Button
                      type="button"
                      variant="outline"
                      size="sm"
                      onClick={() => void toggleProvider(provider)}
                      disabled={busy}
                    >
                      {provider.enabled ? "Disable" : "Enable"}
                    </Button>
                    <Button
                      type="button"
                      variant="ghost"
                      size="sm"
                      onClick={() => setProviderToDelete(provider)}
                      disabled={busy}
                    >
                      <Trash2 />
                      Delete
                    </Button>
                  </div>
                </div>
              </div>
            ))}
          </div>
        )}
      </section>

      <Modal
        isOpen={providerModalOpen}
        onClose={() => setProviderModalOpen(false)}
        size="lg"
        ariaLabel={editingProvider ? "Edit SSO provider" : "Add SSO provider"}
      >
        <ModalHeader
          title={editingProvider ? "Edit SSO provider" : "Add SSO provider"}
          description="Secrets are write-only and are never shown again."
          onClose={() => setProviderModalOpen(false)}
        />
        <ModalBody>
          <form id="sso-provider-form" onSubmit={(event) => void submitProvider(event)} className="space-y-4">
            {formError && (
              <InlineFeedback tone="destructive" title="Could not save provider">
                {formError}
              </InlineFeedback>
            )}
            <div className="grid gap-3 sm:grid-cols-2">
              <div className="space-y-1">
                <label htmlFor="sso-provider-name" className="block text-xs font-medium text-foreground">
                  Provider name
                </label>
                <Input
                  id="sso-provider-name"
                  value={form.name}
                  onChange={(event) => setForm({ ...form, name: event.target.value })}
                  placeholder="Company SSO"
                />
              </div>
              <div className="space-y-1">
                <label htmlFor="sso-provider-protocol" className="block text-xs font-medium text-foreground">
                  Protocol
                </label>
                <Select
                  value={form.protocol}
                  onValueChange={(value) =>
                    setForm({ ...form, protocol: value as SsoProtocol })
                  }
                >
                  <SelectTrigger id="sso-provider-protocol" aria-label="Protocol">
                    <SelectValue />
                  </SelectTrigger>
                  <SelectContent>
                    <SelectItem value="oidc">OIDC</SelectItem>
                    <SelectItem value="saml">SAML 2.0</SelectItem>
                  </SelectContent>
                </Select>
              </div>
              <div className="space-y-1">
                <label htmlFor="sso-provider-domains" className="block text-xs font-medium text-foreground">
                  Allowed email domains
                </label>
                <Input
                  id="sso-provider-domains"
                  value={form.allowedDomains}
                  onChange={(event) => setForm({ ...form, allowedDomains: event.target.value })}
                  placeholder="company.com, subsidiary.com"
                />
              </div>
              <div className="space-y-1">
                <label htmlFor="sso-provider-default-role" className="block text-xs font-medium text-foreground">
                  Default JIT role
                </label>
                <Select
                  value={form.defaultRole}
                  onValueChange={(value) =>
                    setForm({ ...form, defaultRole: value as BranchRole })
                  }
                >
                  <SelectTrigger id="sso-provider-default-role" aria-label="Default JIT role">
                    <SelectValue />
                  </SelectTrigger>
                  <SelectContent>
                    {BRANCH_ROLES.map((role) => (
                      <SelectItem key={role} value={role}>
                        {role}
                      </SelectItem>
                    ))}
                  </SelectContent>
                </Select>
              </div>
            </div>

            {form.protocol === "oidc" ? (
              <div className="grid gap-3 sm:grid-cols-2">
                <div className="space-y-1 sm:col-span-2">
                  <label htmlFor="sso-oidc-issuer" className="block text-xs font-medium text-foreground">
                    Issuer URL
                  </label>
                  <Input
                    id="sso-oidc-issuer"
                    value={form.issuer}
                    onChange={(event) => setForm({ ...form, issuer: event.target.value })}
                    placeholder="https://accounts.google.com or https://login.microsoftonline.com/{tenant}/v2.0"
                  />
                </div>
                <div className="space-y-1">
                  <label htmlFor="sso-oidc-auth-endpoint" className="block text-xs font-medium text-foreground">
                    Authorization endpoint
                  </label>
                  <Input
                    id="sso-oidc-auth-endpoint"
                    value={form.authorizationEndpoint}
                    onChange={(event) => setForm({ ...form, authorizationEndpoint: event.target.value })}
                    placeholder="https://idp.example.com/oauth2/v2/auth"
                  />
                </div>
                <div className="space-y-1">
                  <label htmlFor="sso-oidc-token-endpoint" className="block text-xs font-medium text-foreground">
                    Token endpoint
                  </label>
                  <Input
                    id="sso-oidc-token-endpoint"
                    value={form.tokenEndpoint}
                    onChange={(event) => setForm({ ...form, tokenEndpoint: event.target.value })}
                    placeholder="https://idp.example.com/oauth2/v2/token"
                  />
                </div>
                <div className="space-y-1">
                  <label htmlFor="sso-oidc-jwks-uri" className="block text-xs font-medium text-foreground">
                    JWKS URI
                  </label>
                  <Input
                    id="sso-oidc-jwks-uri"
                    value={form.jwksUri}
                    onChange={(event) => setForm({ ...form, jwksUri: event.target.value })}
                    placeholder="https://idp.example.com/.well-known/jwks.json"
                  />
                </div>
                <div className="space-y-1">
                  <label htmlFor="sso-oidc-client-id" className="block text-xs font-medium text-foreground">
                    Client ID
                  </label>
                  <Input
                    id="sso-oidc-client-id"
                    value={form.clientId}
                    onChange={(event) => setForm({ ...form, clientId: event.target.value })}
                  />
                </div>
                <div className="space-y-1">
                  <label htmlFor="sso-oidc-client-secret" className="block text-xs font-medium text-foreground">
                    Client secret
                  </label>
                  <Input
                    id="sso-oidc-client-secret"
                    type="password"
                    autoComplete="new-password"
                    value={form.clientSecret}
                    onChange={(event) => setForm({ ...form, clientSecret: event.target.value })}
                    placeholder={editingProvider ? "Leave blank to keep existing secret" : "Client secret"}
                  />
                  <p className="text-xs text-foreground-muted">
                    {editingProvider
                      ? "Leave blank to keep the saved secret. The secret is never displayed."
                      : "Stored write-only on the server and never returned by the API."}
                  </p>
                </div>
                <div className="space-y-1">
                  <label htmlFor="sso-oidc-scopes" className="block text-xs font-medium text-foreground">
                    Scopes
                  </label>
                  <Input
                    id="sso-oidc-scopes"
                    value={form.scopes}
                    onChange={(event) => setForm({ ...form, scopes: event.target.value })}
                  />
                </div>
              </div>
            ) : (
              <div className="grid gap-3 sm:grid-cols-2">
                <div className="space-y-1 sm:col-span-2">
                  <label htmlFor="sso-saml-sso-url" className="block text-xs font-medium text-foreground">
                    SSO URL
                  </label>
                  <Input
                    id="sso-saml-sso-url"
                    value={form.ssoUrl}
                    onChange={(event) => setForm({ ...form, ssoUrl: event.target.value })}
                    placeholder="https://idp.example.com/app/.../sso/saml"
                  />
                </div>
                <div className="space-y-1">
                  <label htmlFor="sso-saml-entity-id" className="block text-xs font-medium text-foreground">
                    Entity ID
                  </label>
                  <Input
                    id="sso-saml-entity-id"
                    value={form.entityId}
                    onChange={(event) => setForm({ ...form, entityId: event.target.value })}
                    placeholder="https://idp.example.com/saml-metadata"
                  />
                </div>
                <div className="space-y-1">
                  <label htmlFor="sso-saml-sp-entity-id" className="block text-xs font-medium text-foreground">
                    SP entity ID (optional)
                  </label>
                  <Input
                    id="sso-saml-sp-entity-id"
                    value={form.spEntityId}
                    onChange={(event) => setForm({ ...form, spEntityId: event.target.value })}
                    placeholder="Defaults to the callback URL"
                  />
                </div>
                <div className="space-y-1 sm:col-span-2">
                  <label htmlFor="sso-saml-certificate" className="block text-xs font-medium text-foreground">
                    X.509 signing certificate
                  </label>
                  <Textarea
                    id="sso-saml-certificate"
                    value={form.certificate}
                    onChange={(event) => setForm({ ...form, certificate: event.target.value })}
                    placeholder="-----BEGIN CERTIFICATE-----"
                  />
                </div>
              </div>
            )}

            <div className="grid gap-3 sm:grid-cols-3">
              <div className="space-y-1">
                <label htmlFor="sso-email-claim" className="block text-xs font-medium text-foreground">
                  Email claim / attribute
                </label>
                <Input
                  id="sso-email-claim"
                  value={form.emailClaim}
                  onChange={(event) => setForm({ ...form, emailClaim: event.target.value })}
                  placeholder="email"
                />
              </div>
              <div className="space-y-1">
                <label htmlFor="sso-name-claim" className="block text-xs font-medium text-foreground">
                  Name claim / attribute
                </label>
                <Input
                  id="sso-name-claim"
                  value={form.nameClaim}
                  onChange={(event) => setForm({ ...form, nameClaim: event.target.value })}
                  placeholder={form.protocol === "oidc" ? "name" : "displayName"}
                />
              </div>
              <div className="space-y-1">
                <label htmlFor="sso-groups-claim" className="block text-xs font-medium text-foreground">
                  Groups claim / attribute
                </label>
                <Input
                  id="sso-groups-claim"
                  value={form.groupsClaim}
                  onChange={(event) => setForm({ ...form, groupsClaim: event.target.value })}
                  placeholder="groups"
                />
              </div>
              {form.protocol === "oidc" && (
                <div className="space-y-1">
                  <label htmlFor="sso-email-verified-claim" className="block text-xs font-medium text-foreground">
                    Email verified claim
                  </label>
                  <Input
                    id="sso-email-verified-claim"
                    value={form.emailVerifiedClaim}
                    onChange={(event) =>
                      setForm({ ...form, emailVerifiedClaim: event.target.value })
                    }
                    placeholder="email_verified"
                  />
                </div>
              )}
            </div>

            <div className="space-y-1">
              <label htmlFor="sso-group-role-map" className="block text-xs font-medium text-foreground">
                Group role mappings
              </label>
              <Textarea
                id="sso-group-role-map"
                value={form.groupRoleMap}
                onChange={(event) => setForm({ ...form, groupRoleMap: event.target.value })}
                placeholder={"engineers: editor\ncontractors: viewer"}
              />
              <p className="text-xs text-foreground-muted">
                One mapping per line: group name followed by viewer, contributor, or editor. Admin is never auto-assigned.
              </p>
            </div>

            <div className="flex items-center justify-between gap-4 border-t border-border pt-3">
              <div>
                <p className="text-sm font-medium text-foreground">Provider enabled</p>
                <p className="text-xs text-foreground-muted">
                  Disabled providers are hidden from domain discovery and sign-in.
                </p>
              </div>
              <Switch
                aria-label="Provider enabled"
                checked={form.enabled}
                onCheckedChange={(checked) => setForm({ ...form, enabled: checked })}
              />
            </div>
            {editingProvider && (
              <p className="break-all rounded-lg border border-border bg-muted p-2 font-mono text-2xs text-foreground-muted">
                Redirect / ACS URL: {editingProvider.callbackUrl}
              </p>
            )}
          </form>
        </ModalBody>
        <ModalFooter>
          <Button type="button" variant="outline" onClick={() => setProviderModalOpen(false)}>
            Cancel
          </Button>
          <Button
            type="submit"
            form="sso-provider-form"
            loading={savingProvider}
            loadingLabel="Saving provider"
          >
            Save provider
          </Button>
        </ModalFooter>
      </Modal>

      <ConfirmDialog
        isOpen={Boolean(memberToRemove)}
        onClose={() => setMemberToRemove(null)}
        onConfirm={confirmRemoveMember}
        title="Remove member"
        description={
          memberToRemove
            ? `Remove ${memberToRemove.email} from this workspace? Their branch overrides will also be removed.`
            : ""
        }
        confirmText="Remove member"
        variant="destructive"
      />
      <ConfirmDialog
        isOpen={Boolean(providerToDelete)}
        onClose={() => setProviderToDelete(null)}
        onConfirm={confirmDeleteProvider}
        title="Delete SSO provider"
        description={
          providerToDelete
            ? `Delete ${providerToDelete.name}? Users will no longer be able to sign in through this provider.`
            : ""
        }
        confirmText="Delete provider"
        variant="destructive"
      />
    </div>
  );
}
