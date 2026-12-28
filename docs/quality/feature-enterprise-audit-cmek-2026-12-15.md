# Enterprise 3.2 — Immutable Audit Logging & CMEK — 2026-12-15

Issue: BD-127. Branch: `agent/coder/bd-127` (base `95a6b22`, merged current `origin/stage` `a86cd25`, targets `stage`).
Merge target: `stage` (never `main`).

## What changed

### Backend

- `apps/api/src/models/audit.py` — `AuditLogEntry` (sequence, actor, workspace,
  action, target, safe summary, metadata, UTC timestamp, `prev_hash`,
  `entry_hash`) and single-row `AuditChainHead` anchor. Audit tables have no
  foreign keys so history survives workspace/user deletion.
- `apps/api/src/models/security.py` — `WorkspaceCmekConfig` and
  `WorkspaceCmekKey` (retained wrapped-DEK versions, provider, key id, status,
  retired timestamp).
- `apps/api/src/models/__init__.py` — exports the new models.
- `apps/api/alembic/versions/20261216_0007_bd127_audit_cmek.py` — additive,
  inspector-guarded idempotent migration revising `20261215_0021`
  (re-chained after merging `origin/stage` `a86cd25`); clean downgrade drops
  only the four new tables.
- `apps/api/src/config.py` and `.env.example` — `AUDIT_LOG_ENABLED`,
  `CMEK_ENABLED`, `CMEK_PROVIDER`, `CMEK_LOCAL_MASTER_KEY`,
  `CMEK_AWS_KMS_KEY_ID`, `CMEK_AWS_REGION`, `CMEK_GCP_KMS_KEY_NAME`.
- `apps/api/src/services/audit_service.py` — global SHA-256 hash-chain append
  serialized with a PostgreSQL transaction advisory lock, owner-fallback actor
  resolution for system/seed paths, newest-first query with action/actor/target/
  date filters and pagination, full-chain + head-anchor verification detecting
  row mutation, sequence gaps, tail truncation, and unanchored rows, defensive
  metadata redaction and truncation, and `AUDIT_LOG_ENABLED=false` no-op.
- `apps/api/src/services/security/key_providers.py` — `KeyProvider` protocol,
  `LocalKeyProvider` (AES-256-GCM wrapping with `CMEK_LOCAL_MASTER_KEY`),
  deterministic `InMemoryKeyProvider` for tests, and configuration-gated
  `AwsKmsKeyProvider` / `GcpCloudKmsKeyProvider` adapters that fail closed when
  keys/config/optional SDK are absent.
- `apps/api/src/services/security/cmek.py` — workspace DEK generation/wrapping,
  enable/disable/rotate lifecycle with retained retired key versions,
  AES-256-GCM field encryption with random nonce and `workspace_id:field_name`
  AAD, self-describing envelopes (`provider`, `keyId`, `keyVersion`, nonce,
  ciphertext), safe decrypt failures, and pass-through when global/workspace
  CMEK is disabled. Never stores or returns plaintext DEKs/KEKs/wrapped keys in
  responses or audit metadata.
- `apps/api/src/services/workspace_service.py` — emits audit events for
  workspace create/update/delete, owner permission grants, node
  create/update/delete, chat metadata update/delete with optional explicit
  actor; owner fallback remains for seed/system paths.
- `apps/api/src/routers/workspaces.py` — passes authenticated actor into node/
  chat/workspace mutations and records workspace export events.
- `apps/api/src/routers/auth.py` — records `auth.registered`, `auth.login`, and
  `auth.logout` when a workspace can be attributed; provisioning emits
  workspace/permission/initial-node events.
- `apps/api/src/routers/files.py`, `apps/api/src/services/file_service.py` —
  encrypts persisted `WorkspaceFile.extracted_text` when workspace CMEK is
  active and decrypts on authorized file reads/list/metadata; decryption failures
  return a safe 500 rather than ciphertext.
- `apps/api/src/dependencies.py` — `require_workspace_owner` (404 non-member,
  403 member without owner rights).
- `apps/api/src/services/roadmap/tutor.py` — passes the authenticated `owner_id`
  as `actor_id` when opening/finishing roadmap lessons so lesson node audit
  entries attribute the acting editor rather than falling back to the workspace
  owner.
- `apps/api/src/schemas/security.py`, `apps/api/src/routers/security.py`,
  `apps/api/src/main.py` — owner-gated `GET /audit-log`,
  `POST /audit-log/verify`, `GET/PUT /security/cmek`,
  `POST /security/cmek/rotate`; read-gated `GET /security/status`; router
  registered at `/api/v1`.
- `apps/api/pyproject.toml`, `uv.lock` — declare direct `cryptography>=42.0.0`
  dependency (already present transitively in the lock).
- `apps/api/tests/conftest.py` — cleans the non-FK audit tables at session end.
- New tests:
  - `apps/api/tests/test_audit_log.py`
  - `apps/api/tests/test_cmek.py`
  - `apps/api/tests/test_security_api.py`
  - `apps/api/tests/test_audit_cmek_migration.py`
- Merge follow-up (earlier): merged `origin/stage` (`372eef2`) into the task branch,
  resolved conflicts in `apps/api/src/main.py` (kept the security router plus
  stage's `study_planner`/`teach_back` routers) and
  `apps/api/src/models/__init__.py` (kept audit/CMEK model exports plus stage's
  challenge/learning-modes/study-planner/teach-back exports), and updated the
  single-head assertions in the migration tests to the new head
  `20261215_0020`. Review follow-up (2026-12-16): merged `origin/stage`
  `efea16e`, resolved conflicts preserving stage's imports/debate/weekly-report
  routers and Export/Study buddy/Challenges/Shortcuts settings UI plus the
  security router/tab; added `workspace.exported` audit emission (with format)
  to `GET /{workspace_id}/export/{export_format}`; encrypted roadmap-reference
  `WorkspaceFile.extracted_text` in `services/roadmap/publication.py` through
  `cmek_service.encrypt_field`; regression tests in `test_security_api.py`.
  Second review follow-up (2026-12-16): merged `origin/stage` `a7f7a32`
  (BD-117 onboarding/career templates), resolved the five head-assertion test
  conflicts preserving stage's structural assertions, kept stage's onboarding
  router/model/UI additions alongside the audit/CMEK router, models, settings
  panel, and tests, and re-chained the migration as
  `20261216_0007_bd127_audit_cmek.py` with a single linear Alembic head.
  Third review follow-up (2026-12-16): merged `origin/stage` `a2df091`
  (BD-108 in-canvas quick quiz), resolved the five migration head-assertion
  conflicts preserving stage's structural assertions with the new single head,
  kept both the quiz and security router/model registrations in `main.py` and
  `models/__init__.py`, retained stage's quiz UI/client/tests plus Settings
  quiz entry points alongside the Security tab, and re-chained the migration
  as `20261216_0007_bd127_audit_cmek.py` (`revision =
  "20261216_0007_bd127_audit_cmek"`, `down_revision =
  "20261215_0021"`), with a single linear Alembic head.
  Round-5 refresh (2026-12-16): merged current `origin/stage` `a86cd25`
  (BD-125 collaboration + BD-126 SSO/RBAC), resolved conflicts in
  `.env.example`, `apps/api/src/main.py`, `apps/api/src/routers/auth.py`,
  `apps/api/src/routers/workspaces.py`, `apps/api/src/services/workspace_service.py`,
  `apps/web/src/components/settings/SettingsPage.tsx`, and the five
  migration-head tests. Kept stage's RBAC dependencies (`require_workspace_edit`/
  `require_workspace_admin` and branch-scoped `authorize_workspace_permission`)
  alongside authenticated audit actors, kept both `actor_id` and stage's
  `authenticated_actor_id` on `WorkspaceService.add_node_and_edge`, kept
  Access + Security settings tabs, and moved workspace provisioning audit
  emission into stage's shared `services/user_provisioning.py` so email/Google/
  SSO provisioning paths are all audited. Re-chained the migration after
  stage's linear head `20261215_0021` (BD-122 curriculum + BD-126 RBAC +
  collaboration) as `20261216_0007_bd127_audit_cmek.py` and updated every
  single-head assertion including stage's `test_auto_curriculum_migration.py`
  and `test_enterprise_rbac_sso_migration.py`.

### Frontend

- `apps/web/src/lib/securityApi.ts` — typed security status, audit log
  list/filter/verify, and CMEK config/update/rotate client.
- `apps/web/src/components/settings/SecuritySettingsPanel.tsx` — audit log
  table with filters, pagination, Verify integrity result, and CMEK controls
  (availability explanation instead of dead controls, enable/disable switch,
  provider/key selection, rotation, key-version metadata). Uses shared UI
  primitives and semantic tokens.
- `apps/web/src/components/settings/SettingsPage.tsx` — conditionally shows the
  Security tab only when a workspace is in scope and `/security/status` reports
  `canManage`; `ChatContainer` already passes the active `currentWorkspace` id.
- `apps/web/src/components/settings/__tests__/security-settings.test.tsx` —
  owner/non-owner tab visibility, audit list/filter/pagination/verify (valid and
  failed), CMEK unavailable state, and enable/rotate/disable flow.

### Docs

- `docs/operations/audit-cmek.md` — operator configuration, environment
  variables, provider behavior, key rotation/retirement, API endpoints, and
  limitations.
- `docs/quality/feature-enterprise-audit-cmek-2026-12-15.md` — this evidence
  record.

No shared status files (`docs/ROADMAP.md`, `docs/PRD.md`,
`docs/integration/HANDOFF.md`, `docs/integration/LEARNING_STUDIO_BACKLOG.md`)
were edited.

## Commands and results

Backend tests ran with the repository virtualenv interpreter against isolated
`*_test` PostgreSQL databases created for this task
(`graphmind_bd127_r5_test`, `graphmind_bd127_r5_mig`), because the shared
local test database is used concurrently by other agents. All results below are
from the final merged tree (`origin/stage` `a86cd25`, migration head
`20261216_0007_bd127_audit_cmek`, `down_revision = "20261215_0021"`).

```bash
ENVIRONMENT=test DATABASE_URL="postgresql+asyncpg://balveerd@localhost:5432/graphmind_bd127_r5_test" \
  /Users/balveerd/Projects/AI/GraphMind/.venv/bin/python -m pytest \
  apps/api/tests/test_test_database_guard.py \
  apps/api/tests/test_audit_log.py apps/api/tests/test_cmek.py \
  apps/api/tests/test_security_api.py apps/api/tests/test_audit_cmek_migration.py \
  apps/api/tests/test_challenge_migration.py \
  apps/api/tests/test_study_planner_migration.py apps/api/tests/test_teach_back_migration.py \
  apps/api/tests/test_social_learning_migration.py \
  apps/api/tests/test_debate_weekly_report_migration.py \
  apps/api/tests/test_auto_curriculum_migration.py \
  apps/api/tests/test_enterprise_rbac_sso_migration.py \
  apps/api/tests/test_quiz_migration.py \
  apps/api/tests/test_export_formats.py -q
# 52 passed, 8 warnings (focused audit/CMEK/security/migration/export suite
# on the final merged tree)
```

```bash
ENVIRONMENT=test DATABASE_URL="postgresql+asyncpg://balveerd@localhost:5432/graphmind_bd127_r5_test" \
  /Users/balveerd/Projects/AI/GraphMind/.venv/bin/python -m pytest apps/api/tests -q
# 918 passed, 25 warnings (0:03:16)
```

```bash
/Users/balveerd/Projects/AI/GraphMind/.venv/bin/python -m ruff check \
  apps/api/src apps/api/tests/test_audit_log.py apps/api/tests/test_cmek.py \
  apps/api/tests/test_security_api.py apps/api/tests/test_audit_cmek_migration.py \
  apps/api/tests/conftest.py apps/api/tests/test_challenge_migration.py \
  apps/api/tests/test_debate_weekly_report_migration.py \
  apps/api/tests/test_social_learning_migration.py \
  apps/api/tests/test_study_planner_migration.py \
  apps/api/tests/test_teach_back_migration.py \
  apps/api/tests/test_auto_curriculum_migration.py \
  apps/api/tests/test_enterprise_rbac_sso_migration.py \
  apps/api/alembic/versions/20261216_0007_bd127_audit_cmek.py
# All checks passed

/Users/balveerd/Projects/AI/GraphMind/.venv/bin/python -m mypy \
  apps/api/src/services/audit_service.py apps/api/src/services/security/cmek.py \
  apps/api/src/services/security/key_providers.py apps/api/src/routers/security.py \
  apps/api/src/schemas/security.py apps/api/src/dependencies.py \
  apps/api/src/models/audit.py apps/api/src/models/security.py
# Success: no issues found in 8 source files
```

Alembic verification against isolated `graphmind_bd127_r5_mig` (pre-created
minimal `workspaces` table for the FK, stamped at current stage head
`20261215_0021`):

```bash
ENVIRONMENT=test DATABASE_URL="postgresql+asyncpg://balveerd@localhost:5432/graphmind_bd127_r5_mig" \
  /Users/balveerd/Projects/AI/GraphMind/.venv/bin/python -m alembic heads
# 20261216_0007_bd127_audit_cmek (head)

alembic stamp 20261215_0021
alembic upgrade head        # 20261215_0021 -> 20261216_0007_bd127_audit_cmek
alembic downgrade 20261215_0021  # 20261216_0007_bd127_audit_cmek -> 20261215_0021
alembic upgrade head        # 20261215_0021 -> 20261216_0007_bd127_audit_cmek
alembic current             # 20261216_0007_bd127_audit_cmek (head)
```

Frontend verification (dependencies installed offline with
`pnpm install --offline --frozen-lockfile` in the task worktree):

```bash
pnpm --filter @graphmind/web exec vitest run \
  src/components/settings/__tests__/security-settings.test.tsx \
  src/components/settings/__tests__/access-settings.test.tsx
# 2 files passed, 13 tests passed (6 security + 7 access)

pnpm --filter @graphmind/web test
# 186 test files passed, 1039 tests passed

pnpm --filter @graphmind/web typecheck
# tsc --noEmit passed (no output)

pnpm build
# @graphmind/shared tsc + Next.js production build passed
```

## Behavior covered by tests

- Hash-chain ordering, canonical hash fields, pagination/filter queries,
  mutation detection at the edited sequence, middle-row deletion gap detection,
  tail truncation detection against the head anchor, disabled no-op, and
  metadata secret redaction.
- Required audit event types across workspace/node/chat/export/permission/auth/
  CMEK flows, actor attribution, and verified absence of node content,
  highlighted context, passwords, master keys, and wrapped keys in audit log
  responses and stored metadata.
- Owner-only audit/CMEK authorization (non-member 404, member 403), read-gated
  status, filters/pagination, invalid date-range 422, and tamper reporting via
  the API.
- Local/in-memory provider round-trip, wrong master key/key id, Cloud KMS
  adapters failing closed without config/SDK, CMEK field round-trip, wrong AAD
  field, wrong workspace key lookup, ciphertext tamper detection, missing key
  version failure, key rotation retaining old-version decryptability, disable
  preserving decryptability while new writes pass through, and no-secret audit
  metadata.
- Format export (`GET /{workspace_id}/export/{export_format}`) emits an
  owner-attributed `workspace.exported` audit event with `format` metadata.
- Roadmap-reference files created in `services/roadmap/publication.py` store
  `extracted_text` as a CMEK envelope when enabled and decrypt on file reads.
- File upload/read/list with CMEK enabled stores an encrypted envelope and
  returns plaintext only to authorized readers; after rotation old files still
  decrypt and new writes use version 2; after disable new writes are plaintext
  and old ciphertext still decrypts; default disabled mode leaves behavior
  unchanged and rejects enable with a clear error.
- Migration link to the linear head, single Alembic head across all migration
  files, idempotent fresh upgrade, constraint/index presence, data insertion,
  and clean downgrade removing only the owned tables.
- Frontend Security tab gating, audit table filters/pagination/verification
  states, unavailable-CMEK explanation without dead controls, and
  enable/rotate/disable CMEK API calls with key-version metadata rendering.

## Limitations / follow-ups

- Live AWS KMS / GCP Cloud KMS calls, credential provisioning, and live cloud
  integration tests are out of scope; adapters fail closed unless optional SDK
  and configuration are present and are documented as configuration-gated.
- Only `WorkspaceFile.extracted_text` is wired to CMEK; node content,
  embeddings/chunks, and raw file bytes on disk are not encrypted by this
  feature. Helpers are generic for future fields.
- Audit verification scans the full global chain; large histories may warrant a
  background verification job. Audit export/SIEM forwarding and retention
  automation remain out of scope.
- Shared local test database `graphmind_codex_roadmap_test` is used
  concurrently by other agents and produced unrelated cross-test interference
  during earlier runs; the recorded passing full-suite result above used the
  dedicated isolated `graphmind_bd127_r5_test` database.
