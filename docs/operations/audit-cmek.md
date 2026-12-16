# Immutable Audit Logging & Customer-Managed Encryption Keys (CMEK)

Operator guide for the Enterprise 3.2 compliance features in GraphMind.

## Overview

- **Audit log** (enabled by default): append-only, SHA-256 hash-chained entries
  recorded for workspace mutations and security events. Entries cover workspace
  creation/update/deletion, node creation/update/deletion, chat metadata
  updates/deletion, workspace exports, owner permission grants, CMEK
  enable/disable/rotate, and attributable authentication events
  (registration, login, logout). Each entry records sequence, actor, workspace,
  action, target, UTC timestamp, a safe summary, and allowlisted metadata.
  Content bodies, highlighted context, passwords, tokens, API keys, master
  keys, and wrapped/plaintext DEKs are never written to the audit log; metadata
  keys that look secret are redacted and long values are truncated.
- **CMEK** (disabled by default): optional per-workspace envelope encryption.
  Enabling a workspace generates a random 32-byte data encryption key (DEK),
  wraps it with the configured key provider, and stores only the wrapped DEK and
  key metadata. Encrypted text fields use AES-256-GCM with a fresh 12-byte nonce
  and AAD bound to `workspace_id:field_name`. Currently wired to
  `WorkspaceFile.extracted_text`; helpers are generic for future fields.
  Envelopes are self-describing (`provider`, `keyId`, `keyVersion`, nonce,
  ciphertext), so rotation retains old wrapped key versions for decrypting
  existing values.

## Environment variables

| Variable | Default | Purpose |
| :--- | :--- | :--- |
| `AUDIT_LOG_ENABLED` | `true` | When `false`, audit appends are a no-op. Existing persisted entries remain queryable and verifiable. |
| `CMEK_ENABLED` | `false` | Global switch. Enabling CMEK for a workspace is rejected unless this is `true` and a provider is configured/available. When `false`, new field writes pass through as plaintext. |
| `CMEK_PROVIDER` | `local` | Default provider when a workspace omits one: `local`, `aws_kms`, or `gcp_kms`. |
| `CMEK_LOCAL_MASTER_KEY` | unset | Required for the `local` provider: a 32-byte key encoded as base64/base64url or 64-character hex. Keep it in a secret manager and never commit it. |
| `CMEK_AWS_KMS_KEY_ID` | unset | AWS KMS key id or ARN used to wrap DEKs when `provider=aws_kms`. |
| `CMEK_AWS_REGION` | unset | AWS region for the KMS client. |
| `CMEK_GCP_KMS_KEY_NAME` | unset | GCP Cloud KMS crypto key resource name when `provider=gcp_kms`. |

Example local-provider configuration for a non-production environment:

```bash
CMEK_ENABLED=true
CMEK_PROVIDER=local
# Generate with: openssl rand -base64 32
CMEK_LOCAL_MASTER_KEY=<base64-32-byte-key>
```

## Key providers

- `local` — AES-256-GCM wrapping with `CMEK_LOCAL_MASTER_KEY`. AAD binds the key
  identifier (`cmek-wrap:<keyId>`). Changing the key identifier or master key
  makes existing wrapped keys undecryptable, so preserve the master key for as
  long as retained key versions exist.
- `aws_kms` — requires `CMEK_AWS_KMS_KEY_ID`, `CMEK_AWS_REGION`, the optional
  `boto3` package, and AWS credentials. The adapter fails closed with a clear
  error when any of these are missing. No live AWS KMS calls are made in the
  automated test suite.
- `gcp_kms` — requires `CMEK_GCP_KMS_KEY_NAME`, the optional
  `google-cloud-kms` package, and GCP credentials. Fails closed when missing. No
  live GCP Cloud KMS calls are made in the automated test suite.
- Tests use `InMemoryKeyProvider` (deterministic KEKs derived from a seed) and
  never contact cloud providers.

Deployments that cannot use cloud KMS in this environment should use the
`local` provider with a master key supplied by the platform secret manager, or
leave `CMEK_ENABLED=false` (the default) for unchanged plaintext behavior.

## Workspace behavior and lifecycle

- **Enable**: `PUT /api/v1/workspaces/{workspace_id}/security/cmek` with
  `{"enabled": true, "provider": "...", "keyId": "..."}`. Creates key version 1
  and records `cmek.enabled`. If the same provider/keyId is re-enabled after a
  disable, the existing active key version is preserved.
- **Disable**: `PUT .../security/cmek` with `{"enabled": false}`. Keeps wrapped
  keys and key metadata so previously encrypted values remain decryptable;
  new writes pass through as plaintext. Records `cmek.disabled`.
- **Rotate**: `POST .../security/cmek/rotate` (optional `provider`/`keyId`
  override). Creates a new active key version, marks older versions `retired`
  with a `retired_at` timestamp, and records `cmek.rotated`. Old envelopes keep
  decrypting with their original version; new writes use the new version.
- **Reads**: authorized file reads decrypt stored envelopes back to plaintext.
  Decryption failures return a safe server error and never silently return
  ciphertext as plaintext. Disabling CMEK or rotating keys never orphans
  existing ciphertext.
- **Secrets**: API responses and audit entries never include master keys,
  plaintext DEKs, or wrapped DEKs.

## API endpoints

All endpoints are workspace-scoped under `/api/v1/workspaces/{workspace_id}`:

| Method | Path | Access | Purpose |
| :--- | :--- | :--- | :--- |
| `GET` | `/audit-log` | Owner only | Paginated, filterable entries (`limit` ≤ 100, `offset`, `action`, `actor_id`, `target_type`, `target_id`, `start_date`, `end_date`). Newest first. |
| `POST` | `/audit-log/verify` | Owner only | Re-hashes the global chain and compares it with the head anchor; returns `valid`, `entriesChecked`, `firstInvalidSequence`. |
| `GET` | `/security/status` | Any member (read) | Returns `canManage`, `cmekAvailable`, `cmekEnabled`; non-members receive 404. |
| `GET` | `/security/cmek` | Owner only | Returns availability, active metadata, and retained key versions (never wrapped keys). |
| `PUT` | `/security/cmek` | Owner only | Enable/disable CMEK for the workspace. |
| `POST` | `/security/cmek/rotate` | Owner only | Rotate to a new active DEK version. |

Non-members receive `404` (no existence disclosure); members without owner
rights receive `403` on owner-only routes. The Settings UI shows the
**Security** tab only when the workspace status reports `canManage=true`, and
surfaces an explanatory message instead of dead controls when CMEK is
unavailable.

## Database migration

Additive migration `20261216_0005_bd127_audit_cmek.py` (revises
`20261216_0004_bd108_quiz`) creates `audit_log_entries`, `audit_chain_heads`,
`workspace_cmek_configs`, and `workspace_cmek_keys`. It is inspector-guarded
and idempotent, and downgrade drops only those four tables. `workspace_cmek_*`
rows cascade with workspace deletion; audit tables intentionally have no
foreign keys so history survives deleted workspaces/users.

## Operational verification

Run `POST /audit-log/verify` (or the Settings **Verify integrity** control)
periodically or after incident response. A failed verification reports the
first suspect sequence; preserve database backups and investigate before
appending further entries. Verification detects edited rows, deleted rows,
tail truncation, and unanchored rows.

## Limitations

- Cloud KMS adapters are provided as configuration-gated interfaces; live
  AWS/GCP KMS integration tests and credential provisioning are out of scope.
- Only `WorkspaceFile.extracted_text` is encrypted by CMEK today; node content,
  embeddings, chunks, and raw file bytes on disk are not encrypted by this
  feature.
- Audit log retention automation, SIEM export/forwarding, and external
  timestamp anchoring are not implemented.
- Audit verification scans the full global chain; large audit histories may
  need a background job or pagination in a future iteration.
