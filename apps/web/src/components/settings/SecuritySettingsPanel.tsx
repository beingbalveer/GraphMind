"use client";

import { useCallback, useEffect, useState } from "react";
import { RefreshCw, ShieldCheck } from "lucide-react";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import {
  Select,
  SelectContent,
  SelectItem,
  SelectTrigger,
  SelectValue,
} from "@/components/ui/select";
import { Switch } from "@/components/ui/switch";
import {
  getCmekConfig,
  listAuditLog,
  rotateCmekKey,
  updateCmekConfig,
  verifyAuditLog,
  type AuditLogEntry,
  type AuditVerifyResponse,
  type CmekConfigResponse,
} from "@/lib/securityApi";

const PAGE_SIZE = 10;

interface AppliedFilters {
  action: string;
  actorId: string;
  startDate: string;
  endDate: string;
}

const EMPTY_FILTERS: AppliedFilters = {
  action: "",
  actorId: "",
  startDate: "",
  endDate: "",
};

function toIsoStart(value: string): string | undefined {
  if (!value) return undefined;
  const parsed = new Date(`${value}T00:00:00.000Z`);
  return Number.isNaN(parsed.getTime()) ? undefined : parsed.toISOString();
}

function toIsoEnd(value: string): string | undefined {
  if (!value) return undefined;
  const parsed = new Date(`${value}T23:59:59.999Z`);
  return Number.isNaN(parsed.getTime()) ? undefined : parsed.toISOString();
}

function providerLabel(provider: string): string {
  if (provider === "local") return "Local master key";
  if (provider === "aws_kms") return "AWS KMS";
  if (provider === "gcp_kms") return "GCP Cloud KMS";
  return provider;
}

export interface SecuritySettingsPanelProps {
  workspaceId: string;
}

export function SecuritySettingsPanel({ workspaceId }: SecuritySettingsPanelProps) {
  // Audit log state
  const [entries, setEntries] = useState<AuditLogEntry[]>([]);
  const [total, setTotal] = useState(0);
  const [offset, setOffset] = useState(0);
  const [filterDraft, setFilterDraft] = useState<AppliedFilters>(EMPTY_FILTERS);
  const [appliedFilters, setAppliedFilters] = useState<AppliedFilters>(EMPTY_FILTERS);
  const [auditLoading, setAuditLoading] = useState(false);
  const [auditError, setAuditError] = useState<string | null>(null);
  const [verifying, setVerifying] = useState(false);
  const [verifyResult, setVerifyResult] = useState<AuditVerifyResponse | null>(null);
  const [verifyError, setVerifyError] = useState<string | null>(null);

  // CMEK state
  const [cmek, setCmek] = useState<CmekConfigResponse | null>(null);
  const [cmekLoading, setCmekLoading] = useState(true);
  const [cmekError, setCmekError] = useState<string | null>(null);
  const [savingCmek, setSavingCmek] = useState(false);
  const [rotating, setRotating] = useState(false);
  const [provider, setProvider] = useState("");
  const [keyId, setKeyId] = useState("");

  useEffect(() => {
    let cancelled = false;
    setAuditLoading(true);
    setAuditError(null);
    void listAuditLog(workspaceId, {
      limit: PAGE_SIZE,
      offset,
      action: appliedFilters.action.trim() || undefined,
      actorId: appliedFilters.actorId.trim() || undefined,
      startDate: toIsoStart(appliedFilters.startDate),
      endDate: toIsoEnd(appliedFilters.endDate),
    })
      .then((response) => {
        if (cancelled) return;
        setEntries(response.entries);
        setTotal(response.total);
      })
      .catch(() => {
        if (cancelled) return;
        setAuditError("Could not load the audit log. Please try again.");
      })
      .finally(() => {
        if (!cancelled) setAuditLoading(false);
      });
    return () => {
      cancelled = true;
    };
  }, [workspaceId, offset, appliedFilters]);

  useEffect(() => {
    let cancelled = false;
    setCmekLoading(true);
    setCmekError(null);
    void getCmekConfig(workspaceId)
      .then((config) => {
        if (cancelled) return;
        setCmek(config);
        setProvider(config.provider ?? config.availableProviders[0] ?? "");
        setKeyId(config.keyId ?? "");
      })
      .catch(() => {
        if (cancelled) return;
        setCmekError("Could not load encryption key settings. Please try again.");
      })
      .finally(() => {
        if (!cancelled) setCmekLoading(false);
      });
    return () => {
      cancelled = true;
    };
  }, [workspaceId]);

  const applyFilters = useCallback(() => {
    setOffset(0);
    setAppliedFilters({ ...filterDraft });
  }, [filterDraft]);

  const clearFilters = useCallback(() => {
    setFilterDraft(EMPTY_FILTERS);
    setAppliedFilters(EMPTY_FILTERS);
    setOffset(0);
  }, []);

  const verifyIntegrity = useCallback(async () => {
    setVerifying(true);
    setVerifyError(null);
    setVerifyResult(null);
    try {
      const result = await verifyAuditLog(workspaceId);
      setVerifyResult(result);
    } catch {
      setVerifyError("Could not verify audit log integrity. Please try again.");
    } finally {
      setVerifying(false);
    }
  }, [workspaceId]);

  const applyCmekResponse = useCallback((config: CmekConfigResponse) => {
    setCmek(config);
    setProvider(config.provider ?? config.availableProviders[0] ?? "");
    setKeyId(config.keyId ?? "");
  }, []);

  const toggleCmek = useCallback(
    async (checked: boolean) => {
      if (savingCmek) return;
      setSavingCmek(true);
      setCmekError(null);
      try {
        const config = await updateCmekConfig(workspaceId, {
          enabled: checked,
          provider: provider || undefined,
          keyId: keyId.trim() || undefined,
        });
        applyCmekResponse(config);
      } catch {
        setCmekError(
          checked
            ? "Could not enable customer-managed encryption with this configuration."
            : "Could not disable customer-managed encryption. Please try again.",
        );
      } finally {
        setSavingCmek(false);
      }
    },
    [applyCmekResponse, keyId, provider, savingCmek, workspaceId],
  );

  const rotateKey = useCallback(async () => {
    if (rotating) return;
    setRotating(true);
    setCmekError(null);
    try {
      const config = await rotateCmekKey(workspaceId, {
        provider: provider || undefined,
        keyId: keyId.trim() || undefined,
      });
      applyCmekResponse(config);
    } catch {
      setCmekError("Could not rotate the encryption key. Check the provider configuration.");
    } finally {
      setRotating(false);
    }
  }, [applyCmekResponse, keyId, provider, rotating, workspaceId]);

  const providerOptions = cmek
    ? Array.from(
        new Set(
          [
            ...cmek.availableProviders,
            ...(cmek.provider ? [cmek.provider] : []),
          ].filter(Boolean),
        ),
      )
    : [];

  const pageStart = total === 0 ? 0 : offset + 1;
  const pageEnd = Math.min(offset + PAGE_SIZE, total);

  return (
    <div className="max-w-2xl space-y-8">
      <section className="space-y-4" aria-labelledby="audit-log-heading">
        <div className="space-y-1">
          <h2 id="audit-log-heading" className="text-sm font-medium text-foreground">
            Audit log
          </h2>
          <p className="text-sm text-foreground-muted">
            A tamper-evident, hash-chained record of workspace activity. Entries
            never include conversation bodies, secrets, or encryption key material.
          </p>
        </div>

        <div className="grid gap-3 sm:grid-cols-2">
          <Input
            aria-label="Filter by action"
            placeholder="Action (e.g. node.created)"
            value={filterDraft.action}
            onChange={(event) =>
              setFilterDraft((current) => ({ ...current, action: event.target.value }))
            }
          />
          <Input
            aria-label="Filter by actor"
            placeholder="Actor user id"
            value={filterDraft.actorId}
            onChange={(event) =>
              setFilterDraft((current) => ({ ...current, actorId: event.target.value }))
            }
          />
          <Input
            aria-label="From date"
            type="date"
            value={filterDraft.startDate}
            onChange={(event) =>
              setFilterDraft((current) => ({ ...current, startDate: event.target.value }))
            }
          />
          <Input
            aria-label="To date"
            type="date"
            value={filterDraft.endDate}
            onChange={(event) =>
              setFilterDraft((current) => ({ ...current, endDate: event.target.value }))
            }
          />
        </div>

        <div className="flex flex-wrap items-center gap-2">
          <Button size="sm" variant="outline" onClick={applyFilters}>
            Apply filters
          </Button>
          <Button size="sm" variant="ghost" onClick={clearFilters}>
            Clear filters
          </Button>
          <Button
            size="sm"
            variant="outline"
            onClick={() => void verifyIntegrity()}
            loading={verifying}
            loadingLabel="Verifying audit log"
          >
            <ShieldCheck />
            Verify integrity
          </Button>
        </div>

        {verifyResult && (
          <p
            role="status"
            className={
              verifyResult.valid
                ? "flex items-center gap-2 rounded-lg border border-success bg-success-bg px-3 py-2 text-xs text-success"
                : "flex items-center gap-2 rounded-lg border border-destructive bg-destructive-bg px-3 py-2 text-xs text-destructive"
            }
          >
            {verifyResult.valid
              ? `Audit chain verified: ${verifyResult.entriesChecked} entries checked.`
              : `Audit chain verification failed at sequence ${
                  verifyResult.firstInvalidSequence ?? "unknown"
                } (${verifyResult.entriesChecked} entries checked).`}
          </p>
        )}
        {verifyError && (
          <p role="alert" className="text-xs text-destructive">
            {verifyError}
          </p>
        )}
        {auditError && (
          <p role="alert" className="text-xs text-destructive">
            {auditError}
          </p>
        )}

        <div className="overflow-x-auto rounded-xl border border-border">
          <table className="w-full text-left text-sm" aria-label="Audit log entries">
            <thead>
              <tr className="border-b border-border bg-muted text-xs text-foreground-muted">
                <th scope="col" className="px-3 py-2 font-medium">Sequence</th>
                <th scope="col" className="px-3 py-2 font-medium">Time</th>
                <th scope="col" className="px-3 py-2 font-medium">Actor</th>
                <th scope="col" className="px-3 py-2 font-medium">Action</th>
                <th scope="col" className="px-3 py-2 font-medium">Target</th>
                <th scope="col" className="px-3 py-2 font-medium">Summary</th>
              </tr>
            </thead>
            <tbody>
              {auditLoading ? (
                <tr>
                  <td
                    colSpan={6}
                    role="status"
                    className="px-3 py-4 text-xs text-foreground-muted"
                  >
                    Loading audit entries…
                  </td>
                </tr>
              ) : entries.length === 0 ? (
                <tr>
                  <td colSpan={6} className="px-3 py-4 text-xs text-foreground-muted">
                    No audit entries match these filters.
                  </td>
                </tr>
              ) : (
                entries.map((entry) => (
                  <tr
                    key={entry.id}
                    className="border-b border-border-subtle last:border-b-0"
                  >
                    <td className="px-3 py-2 font-mono text-xs text-foreground-muted">
                      {entry.sequence}
                    </td>
                    <td className="whitespace-nowrap px-3 py-2 text-xs text-foreground-muted">
                      {new Date(entry.createdAt).toLocaleString()}
                    </td>
                    <td className="px-3 py-2 font-mono text-xs">
                      {entry.actorId ?? "system"}
                    </td>
                    <td className="px-3 py-2 text-xs">
                      <Badge variant="secondary">{entry.action}</Badge>
                    </td>
                    <td className="px-3 py-2 font-mono text-xs text-foreground-muted">
                      {entry.targetType
                        ? `${entry.targetType}${entry.targetId ? `: ${entry.targetId}` : ""}`
                        : "—"}
                    </td>
                    <td className="px-3 py-2 text-xs text-foreground">{entry.summary}</td>
                  </tr>
                ))
              )}
            </tbody>
          </table>
        </div>

        <div className="flex flex-wrap items-center justify-between gap-2">
          <span className="text-xs text-foreground-muted">
            {total === 0
              ? "0 entries"
              : `Showing ${pageStart}–${pageEnd} of ${total}`}
          </span>
          <div className="flex items-center gap-2">
            <Button
              size="sm"
              variant="outline"
              onClick={() => setOffset((current) => Math.max(0, current - PAGE_SIZE))}
              disabled={offset === 0 || auditLoading}
            >
              Previous
            </Button>
            <Button
              size="sm"
              variant="outline"
              onClick={() => setOffset((current) => current + PAGE_SIZE)}
              disabled={offset + PAGE_SIZE >= total || auditLoading}
            >
              Next
            </Button>
          </div>
        </div>
      </section>

      <section className="space-y-4" aria-labelledby="cmek-heading">
        <div className="space-y-1">
          <h2 id="cmek-heading" className="text-sm font-medium text-foreground">
            Customer-managed encryption keys (CMEK)
          </h2>
          <p className="text-sm text-foreground-muted">
            Optionally wrap workspace data encryption keys with your own key
            provider. Key material and wrapped keys are never shown or returned.
          </p>
        </div>

        {cmekLoading ? (
          <p role="status" className="text-xs text-foreground-muted">
            Loading encryption key settings…
          </p>
        ) : (
          <>
            {cmekError && (
              <p role="alert" className="text-xs text-destructive">
                {cmekError}
              </p>
            )}
            {cmek && (cmek.available || cmek.enabled) ? (
              <div className="space-y-4">
                <div className="flex flex-col justify-between gap-3 border-y border-border py-4 sm:flex-row sm:items-center">
                  <div className="space-y-0.5">
                    <p className="text-sm font-medium text-foreground">
                      Customer-managed encryption
                    </p>
                    <p className="text-xs text-foreground-muted">
                      Encrypt newly persisted sensitive workspace text fields and
                      retain key versions for decryption after rotation.
                    </p>
                  </div>
                  <div className="flex items-center gap-3">
                    <Badge variant={cmek.enabled ? "success" : "secondary"}>
                      {cmek.enabled ? "Enabled" : "Disabled"}
                    </Badge>
                    <Switch
                      aria-label="Customer-managed encryption keys"
                      checked={cmek.enabled}
                      disabled={savingCmek || (!cmek.enabled && !cmek.available)}
                      onCheckedChange={(checked) => void toggleCmek(checked)}
                    />
                  </div>
                </div>

                {cmek.available && (
                  <div className="grid gap-3 sm:grid-cols-[minmax(0,1fr)_minmax(0,1fr)_auto] sm:items-end">
                    <div className="space-y-1">
                      <label htmlFor="cmek-provider" className="text-xs font-medium text-foreground">
                        Key provider
                      </label>
                      <Select value={provider} onValueChange={(value) => setProvider(String(value))}>
                        <SelectTrigger id="cmek-provider" aria-label="Key provider" className="w-full">
                          <SelectValue />
                        </SelectTrigger>
                        <SelectContent>
                          {providerOptions.map((option) => (
                            <SelectItem key={option} value={option}>
                              {providerLabel(option)}
                            </SelectItem>
                          ))}
                        </SelectContent>
                      </Select>
                    </div>
                    <div className="space-y-1">
                      <label htmlFor="cmek-key-id" className="text-xs font-medium text-foreground">
                        Key identifier
                      </label>
                      <Input
                        id="cmek-key-id"
                        aria-label="Key identifier"
                        placeholder="Provider key id or ARN"
                        value={keyId}
                        onChange={(event) => setKeyId(event.target.value)}
                      />
                    </div>
                    <Button
                      variant="outline"
                      onClick={() => void rotateKey()}
                      loading={rotating}
                      loadingLabel="Rotating encryption key"
                      disabled={!cmek.enabled || savingCmek}
                    >
                      <RefreshCw />
                      Rotate key
                    </Button>
                  </div>
                )}

                {cmek.enabled && (
                  <div className="grid gap-2 rounded-xl border border-border p-3 text-xs sm:grid-cols-3">
                    <div>
                      <p className="text-foreground-muted">Provider</p>
                      <p className="font-medium text-foreground">
                        {cmek.provider ? providerLabel(cmek.provider) : "—"}
                      </p>
                    </div>
                    <div>
                      <p className="text-foreground-muted">Key identifier</p>
                      <p className="break-all font-mono text-foreground">{cmek.keyId ?? "—"}</p>
                    </div>
                    <div>
                      <p className="text-foreground-muted">Active key version</p>
                      <p className="font-mono text-foreground">
                        v{cmek.currentKeyVersion ?? 1}
                      </p>
                    </div>
                  </div>
                )}

                {cmek.keys.length > 0 && (
                  <div className="overflow-x-auto rounded-xl border border-border">
                    <table className="w-full text-left text-sm" aria-label="CMEK key versions">
                      <thead>
                        <tr className="border-b border-border bg-muted text-xs text-foreground-muted">
                          <th scope="col" className="px-3 py-2 font-medium">Version</th>
                          <th scope="col" className="px-3 py-2 font-medium">Status</th>
                          <th scope="col" className="px-3 py-2 font-medium">Provider</th>
                          <th scope="col" className="px-3 py-2 font-medium">Key identifier</th>
                          <th scope="col" className="px-3 py-2 font-medium">Created</th>
                          <th scope="col" className="px-3 py-2 font-medium">Retired</th>
                        </tr>
                      </thead>
                      <tbody>
                        {cmek.keys.map((key) => (
                          <tr
                            key={key.keyVersion}
                            className="border-b border-border-subtle last:border-b-0"
                          >
                            <td className="px-3 py-2 font-mono text-xs">v{key.keyVersion}</td>
                            <td className="px-3 py-2 text-xs">
                              <Badge variant={key.status === "active" ? "success" : "secondary"}>
                                {key.status}
                              </Badge>
                            </td>
                            <td className="px-3 py-2 text-xs">{providerLabel(key.provider)}</td>
                            <td className="break-all px-3 py-2 font-mono text-xs text-foreground-muted">
                              {key.keyId}
                            </td>
                            <td className="whitespace-nowrap px-3 py-2 text-xs text-foreground-muted">
                              {new Date(key.createdAt).toLocaleString()}
                            </td>
                            <td className="whitespace-nowrap px-3 py-2 text-xs text-foreground-muted">
                              {key.retiredAt ? new Date(key.retiredAt).toLocaleString() : "—"}
                            </td>
                          </tr>
                        ))}
                      </tbody>
                    </table>
                  </div>
                )}
              </div>
            ) : cmek ? (
              <p
                role="status"
                className="rounded-xl border border-border bg-surface p-3 text-xs text-foreground-muted"
              >
                Customer-managed encryption keys are not available in this
                deployment. An operator must set CMEK_ENABLED=true and configure a
                key provider (CMEK_PROVIDER plus CMEK_LOCAL_MASTER_KEY or cloud KMS
                settings) before workspace keys can be enabled.
              </p>
            ) : null}
          </>
        )}
      </section>
    </div>
  );
}
