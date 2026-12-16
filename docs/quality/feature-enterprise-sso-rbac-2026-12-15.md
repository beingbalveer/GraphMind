# Evidence — Enterprise SSO (SAML 2.0 / OIDC) and scoped RBAC (BD-126)

- **Date:** 2026-12-15 (merge/review follow-ups finalized 2026-12-16)
- **Branch:** `agent/coder/bd-126` (started from `3c848e1`; merged current `origin/stage` `a7f7a32` in the round-3 follow-up; targets `stage`)
- **Feature:** `docs/ROADMAP.md` §3.2 identity and access — Enterprise SSO (OIDC/SAML) and role-based access control (Viewer, Contributor, Editor, Admin scoped per workspace and branch)
- **Merge / review follow-ups:** Merged current `origin/stage` (`8e233e5`, which includes BD-121 social learning, BD-124 mobile/extensions, BD-128 canvas topology expansion, and BD-111 learning stats) after review sent the branch back. Resolved merge conflicts in the migration head assertions, keeping both stage additions and RBAC/SSO. Re-IDed the enterprise migration from the colliding `20261215_0016` to `20261215_0018` (`down_revision = "20261215_0017"`) after stage's `20261215_0016_expand_canvas_topology_key` and `20261215_0017_add_learning_stats`; updated all single-head assertions to `20261215_0018`. Fixed branch-override bypasses on body-scoped node routes: `POST /discovery/related/accept`, `POST /discovery/enrich`, and `POST /comparisons` now authorize using the request-body node IDs (comparisons checks both nodes), with regression coverage in `test_enterprise_rbac.py::test_body_node_routes_enforce_branch_overrides`.
- **Round-2 follow-up (2026-12-16):** Merged current `origin/stage` (`efea16e`, BD-118 prerequisite gates, BD-120 import/export, BD-123 debate/weekly reports; stage head `20261215_0019_bd123`) and re-chained the enterprise migration to `20261215_0020_add_enterprise_rbac_sso.py` (`down_revision = "20261215_0019_bd123"`), updating all single-head assertions to `20261215_0020`. Fixed contributor denial on learning-stats writes: `POST /learning-stats/activity`, `.../flashcards/{id}/reviews`, and `.../streak/freeze` now use `require_workspace_contribute`. Fixed tree-scoped chat authorizing the root instead of the active node: chat completions/stream now authorize `parent_node_id or tree.active_node_id`. Hardened server-side `create_subnode` tool writes to fail closed without an authenticated actor context and to enforce `content.contribute` on the resolved parent branch; chat tool calls are bound to the request workspace/target with the actor set server-side.
- **Round-3 follow-up (2026-12-16):** Merged current `origin/stage` (`a7f7a32`, BD-117 onboarding goal-setting and career path templates; stage head `20261215_0020_onboarding`) and renamed/re-chained the enterprise migration to `apps/api/alembic/versions/20261216_0001_bd126_rbac.py` (`revision = "20261216_0001_bd126_rbac"`, `down_revision = "20261215_0020_onboarding"`), updating every single-head assertion to `20261216_0001_bd126_rbac`. Closed the three round-3 authorization findings:
  1. `POST /roadmap/topics/{topic_id}/self-assessment` in `apps/api/src/routers/curriculum.py` now uses `ContributeAccess` (`content.contribute`) instead of `WriteAccess`, so contributors can self-assess while viewers remain 403 and non-members remain 404.
  2. The no-tree `topic_session_id` branch of `_verified_topic_context` in `apps/api/src/routers/chat.py` now enforces `require_workspace_contribute_base(..., branch_node_id=row.chat_id)` before building context, covering `/chat/completions` as well as `/chat/stream` (viewer 403, contributor 200, branch-override viewer 403, outsider 404, unauthenticated 401).
  3. Workspace-scoped chat with no tree/parent/topic now requires an authenticated user and `require_workspace_contribute_base(workspace_id, user, session)` in `_verified_topic_context`, and `stream_chat`'s duplicate guard fails closed (`401` when unauthenticated) and always authorizes when `workspace_id` is set (contributor 200; viewer 403; outsider 404; invalid token 401; missing credentials 401/404).

## What changed

### Backend — RBAC
- `apps/api/src/models/rbac.py` — additive `workspace_branch_roles` model with workspace/branch/user uniqueness, branch-role check constraint (`viewer`/`contributor`/`editor`), cascade on branch node/member/workspace deletion.
- `apps/api/src/services/rbac.py` — central role matrix (`viewer`, `contributor`, `editor`, `admin`; legacy `owner` → `admin`), permission helpers, branch override resolution (nearest ancestor, never grants admin/workspace read, admins not downgraded), admin counting and invariant helpers.
- `apps/api/src/dependencies.py` — permission dependency factory plus backward-compatible `require_workspace_read`/`require_workspace_write` aliases; non-members 404, denied roles 403, branch node scope resolution from path params.
- `apps/api/src/routers/workspace_access.py` — `GET /workspaces/{id}/access`, member list/add/role-change/remove, branch override put/delete; blocks removing/demoting the workspace owner, enforces last-admin invariant, rejects cross-workspace members/branches.
- `apps/api/src/schemas/rbac.py` — camelCase request/response schemas.
- `apps/api/src/routers/{workspaces,chat,canvas,curator,curriculum,files,flashcards,mastery,teach_back,challenges,discovery,learning_modes,study_planner,roadmap_jobs}.py` — enforce `content.contribute` for chat turns, personal learning activity, node/message creation, and `content.edit` for content/structure edits, `workspace.admin` for workspace delete/members/SSO. Existing owner/editor write behavior and viewer 403 / non-member 404 contracts preserved. Discovery accept/enrich and comparison generation resolve branch overrides from body node IDs (`discovery.py`, `learning_modes.py`).
- `apps/api/src/routers/curriculum.py` — `POST /roadmap/topics/{topic_id}/self-assessment` uses `ContributeAccess`; `PrerequisiteService.set_self_assessment` authorizes `content.contribute` via `ProgressService.authorize(write=True)`.
- `apps/api/src/services/roadmap/{curriculum_repository,progress,publication,public_snapshots,revision_service}.py` — shared RBAC helper instead of direct membership/role checks, preserving publication owner/admin boundaries.
- Merged stage surfaces: `services/roadmap/gallery_publication.py` uses `get_workspace_role == admin` (owner/admin publish, others 403), `routers/flashcards.py` `workspace_router` stays read-gated, `study_buddy_service.py` and `weekly_challenges.py` use shared role helpers for their editor/admin write boundaries, and read-replica routes in `routers/workspaces.py` keep primary-session permission dependencies.
- `apps/api/src/routers/learning_stats.py` — own-activity writes (`activity`, flashcard `reviews`, `streak/freeze`) require `content.contribute`; dashboard stays `workspace.read`.
- `apps/api/src/routers/chat.py` + `apps/api/src/services/graph_tools.py` — tree chat authorizes the persisted target (`parent_node_id or tree.active_node_id`); no-tree `topic_session_id` chat enforces `content.contribute` with branch override scoping on the topic chat node; workspace-scoped fallback chat requires an authenticated user and `content.contribute`; `stream_chat`'s guard fails closed. Tool calls are bound to the request workspace/target and run with a server-set actor contextvar; `CreateSubnodeTool` fails closed without an actor and enforces `content.contribute` on the resolved parent branch before persisting.

### Backend — SSO
- `apps/api/src/models/sso.py` — additive `sso_providers`, `sso_domains`, `sso_identities`, `sso_auth_flows`, `sso_consumed_assertions` models with unique normalized domains and assertion replay uniqueness.
- `apps/api/src/services/sso.py` — provider abstraction with injectable HTTP transport: OIDC authorization-code + PKCE/state/nonce, code exchange, JWKS signature/issuer/audience/nonce/expiry validation, verified-email/allowed-domain checks; SAML SP-initiated AuthnRequest/RelayState and signed Response/assertion validation with safe XML precheck (DTD/entity rejection), X.509 signature verification, audience/recipient/conditions/InResponseTo checks; single-use expiring flow state, jti/assertion replay rejection, JIT user provisioning with personal workspace creation, verified-email linking, group/default role mapping limited to `viewer`/`contributor`/`editor` (never `admin`), existing manual roles preserved.
- `apps/api/src/services/user_provisioning.py` — shared JIT user provisioning helper.
- `apps/api/src/routers/sso.py` — admin provider CRUD (`/workspaces/{id}/sso/providers`, write-only OIDC secret, `hasClientSecret` only), public domain discovery (`/api/v1/auth/sso/discover`), start/callback routes setting normal auth cookies and server-validated safe relative return paths.
- `apps/api/src/routers/auth.py`, `apps/api/src/config.py`, `apps/api/src/main.py` — SSO settings (`SSO_CALLBACK_BASE_URL`), router registration, existing email/password and Google auth preserved.
- `apps/api/src/schemas/sso.py` — redacted provider schemas, camelCase aliases, validation for domains/roles.
- `apps/api/alembic/versions/20261216_0001_bd126_rbac.py` — additive, idempotent/reversible migration chained after `20261215_0020_onboarding` (unique revision `20261216_0001_bd126_rbac`), with owner-membership backfill/legacy-role normalization.

### Frontend
- `apps/web/src/lib/accessApi.ts` — typed access/members/branch-overrides/SSO API client.
- `apps/web/src/components/settings/AccessSettings.tsx`, `SettingsPage.tsx` — admin Access settings tab using shared primitives/semantic tokens: member list/add/role select/remove, branch overrides, SSO provider add/edit/enable/delete with OIDC/SAML fields, write-only secret placeholder, callback URL help, real loading/error/success states; non-admins see read-only role info. Merged settings keeps stage additions.
- `apps/web/src/app/login/page.tsx` — domain-based "Continue with SSO" discovery, provider button, OIDC redirect or SAML form POST, sanitized `next`, existing email/password and Google login unchanged.
- `apps/web/src/components/settings/__tests__/access-settings.test.tsx`, `apps/web/src/app/login/__tests__/sso-login.test.tsx` — admin/non-admin settings, role mutation, SSO config/secret preservation, discovery/start, hostile redirect rejection, accessibility.
- `docs/enterprise-sso-rbac.md` — role matrix, management API, branch override semantics, OIDC/SAML fields and Google Workspace/Okta/Entra setup examples, callback URL and security notes.

### Tests
- `apps/api/tests/test_enterprise_rbac.py` — role/action matrix, cross-workspace isolation, last-admin/owner protection, branch overrides and non-member non-grant, body-scoped node routes (discovery accept/enrich, comparisons) respecting branch overrides; learning-stats contributor writes (activity/flashcard review/streak freeze 201, viewer 403, outsider 404); tree chat authorizing `tree.activeNodeId` with no `parentNodeId` (restricted 403 on completions and stream, allowed root 200); `create_subnode` tool fail-closed without actor context and branch-override enforcement; self-assessment matrix (contributor 200, viewer 403, outsider 404); topic-session chat authorization for `/chat/completions` and `/chat/stream` (contributor 200, demoted viewer 403, branch-override viewer 403, outsider 404, unauthenticated 401); workspace-scoped fallback chat authorization on both endpoints (contributor 200, viewer 403, outsider 404, invalid token 401, missing credentials 401/404); also covers merged stage routes (study buddy invite/state, gallery publication owner/admin boundary, workspace flashcards read, weekly-challenge workspace authorization).
- `apps/api/tests/test_enterprise_sso.py` — OIDC CRUD/discovery/secret redaction, mocked OIDC flow/JIT/role mapping/validation/replay, existing-user linking, mocked SAML flow/signature validation, domain uniqueness, open-redirect helpers, existing auth regression.
- `apps/api/tests/test_enterprise_rbac_sso_migration.py` — single linear head assertion (`20261216_0001_bd126_rbac`, `down_revision = "20261215_0020_onboarding"`), fresh/idempotent/reversible migration, owner-membership backfill and legacy-row preservation.
- Updated merged stage migration head assertions in `test_challenge_migration.py`, `test_debate_weekly_report_migration.py`, `test_study_planner_migration.py`, `test_teach_back_migration.py`, `test_social_learning_migration.py`, and `test_enterprise_rbac_sso_migration.py`.

## Commands run and results

Isolated DBs (never the live dev DB): `graphmind_bd126_r9_test` for app tests and `graphmind_bd126_r9_mig_test` for the Alembic chain round-trip (round-3 follow-up run, 2026-12-16).

```bash
ENVIRONMENT=test DATABASE_URL="postgresql+asyncpg://balveerd@localhost:5432/graphmind_bd126_r9_mig_test" \
  /Users/balveerd/Projects/AI/GraphMind/.venv/bin/python -m alembic heads
# 20261216_0001_bd126_rbac (head)

# Isolated DB initialized with Base.metadata.create_all, enterprise-owned tables dropped,
# then stamped at previous head 20261215_0020_onboarding:
ENVIRONMENT=test DATABASE_URL="postgresql+asyncpg://balveerd@localhost:5432/graphmind_bd126_r9_mig_test" \
  /Users/balveerd/Projects/AI/GraphMind/.venv/bin/python -m alembic upgrade head
# 20261215_0020_onboarding -> 20261216_0001_bd126_rbac: add enterprise RBAC branch roles and SSO tables
ENVIRONMENT=test DATABASE_URL="postgresql+asyncpg://balveerd@localhost:5432/graphmind_bd126_r9_mig_test" \
  /Users/balveerd/Projects/AI/GraphMind/.venv/bin/python -m alembic upgrade head
# no-op (idempotent)
ENVIRONMENT=test DATABASE_URL="postgresql+asyncpg://balveerd@localhost:5432/graphmind_bd126_r9_mig_test" \
  /Users/balveerd/Projects/AI/GraphMind/.venv/bin/python -m alembic current
# 20261216_0001_bd126_rbac (head)
ENVIRONMENT=test DATABASE_URL="postgresql+asyncpg://balveerd@localhost:5432/graphmind_bd126_r9_mig_test" \
  /Users/balveerd/Projects/AI/GraphMind/.venv/bin/python -m alembic downgrade 20261215_0020_onboarding
# 20261216_0001_bd126_rbac -> 20261215_0020_onboarding: drops enterprise-owned tables/indexes
ENVIRONMENT=test DATABASE_URL="postgresql+asyncpg://balveerd@localhost:5432/graphmind_bd126_r9_mig_test" \
  /Users/balveerd/Projects/AI/GraphMind/.venv/bin/python -m alembic upgrade head
ENVIRONMENT=test DATABASE_URL="postgresql+asyncpg://balveerd@localhost:5432/graphmind_bd126_r9_mig_test" \
  /Users/balveerd/Projects/AI/GraphMind/.venv/bin/python -m alembic current
# 20261216_0001_bd126_rbac (head)
```

```bash
ENVIRONMENT=test DATABASE_URL="postgresql+asyncpg://balveerd@localhost:5432/graphmind_bd126_r9_test" \
  /Users/balveerd/Projects/AI/GraphMind/.venv/bin/python -m pytest apps/api/tests/test_enterprise_rbac.py \
  apps/api/tests/test_enterprise_rbac_sso_migration.py apps/api/tests/test_challenge_migration.py \
  apps/api/tests/test_debate_weekly_report_migration.py apps/api/tests/test_social_learning_migration.py \
  apps/api/tests/test_study_planner_migration.py apps/api/tests/test_teach_back_migration.py -q
# 25 passed, 3 warnings

ENVIRONMENT=test DATABASE_URL="postgresql+asyncpg://balveerd@localhost:5432/graphmind_bd126_r9_test" \
  /Users/balveerd/Projects/AI/GraphMind/.venv/bin/python -m pytest apps/api/tests/test_enterprise_rbac.py -q
# 13 passed in 33.13s (includes 5 new round-3 regression tests/cases)

ENVIRONMENT=test DATABASE_URL="postgresql+asyncpg://balveerd@localhost:5432/graphmind_bd126_r9_test" \
  /Users/balveerd/Projects/AI/GraphMind/.venv/bin/python -m pytest apps/api/tests -q
# 846 passed, 18 warnings in 280.77s
```

```bash
/Users/balveerd/Projects/AI/GraphMind/.venv/bin/python -m ruff check \
  apps/api/src/routers/chat.py apps/api/src/routers/curriculum.py apps/api/tests/test_enterprise_rbac.py \
  apps/api/tests/test_enterprise_rbac_sso_migration.py apps/api/alembic/versions/20261216_0001_bd126_rbac.py \
  apps/api/tests/test_challenge_migration.py apps/api/tests/test_debate_weekly_report_migration.py \
  apps/api/tests/test_social_learning_migration.py apps/api/tests/test_study_planner_migration.py \
  apps/api/tests/test_teach_back_migration.py
# All checks passed!
```

```bash
pnpm install --offline --frozen-lockfile

pnpm --filter @graphmind/web exec vitest run
# 177 files passed, 984 tests passed

pnpm --filter @graphmind/web typecheck   # tsc --noEmit passed
pnpm --filter @graphmind/web lint        # passed (pre-existing warnings in unrelated files only)
pnpm --filter @graphmind/web build       # production build succeeded; /login and settings routes compiled
```

## Limitations / follow-ups

- No live IdP or network calls: OIDC/SAML flows are verified against deterministic mock transports, JWKS, and signed assertion fixtures. Existing Google/email auth is regression-tested.
- SAML XML-DSig verification uses the in-repo canonicalization/signature implementation over `cryptography` (no `xmlsec` dependency); safe XML prechecks reject DTD/entities, and tests cover invalid signatures/claims/conditions and replay. A dedicated XML security library would be a hardening follow-up if new SAML edge profiles are needed.
- SSO client secrets are stored in the provider row for runtime exchange, never returned (write-only field, `hasClientSecret` only) and never logged; envelope encryption/CMEK is out of scope (BD-127).
- SCIM directory sync/provisioning lifecycle, email invitation delivery/SMTP, audit logging, and CMEK are out of scope per plan.
- Group role mapping and default roles deliberately exclude `admin`; workspace admins must still be assigned manually.
- No changes to shared status docs (`docs/ROADMAP.md`, `docs/PRD.md`, `docs/integration/HANDOFF.md`, `docs/integration/LEARNING_STUDIO_BACKLOG.md`); final reconciliation is BD-130.
