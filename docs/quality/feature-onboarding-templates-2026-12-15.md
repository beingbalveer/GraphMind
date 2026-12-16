# Onboarding goal-setting flow and career path templates — verification record

Branch: `agent/coder/bd-117` (task-scoped worktree from baseline `566155c`; merge target `stage`).
Post-merge commits verified: `ec7d6eb` (merges `origin/stage` at `372eef2`) and `9344fd9` (updates stage migration tests' single-head assertion to the new head).
Round-2 re-verification (2026-12-16): `6ab622b` merges current `origin/stage` at `efea16e`
(BD-123 debate/weekly-report landed at migration `20261215_0019_bd123`), resolves the four
merge conflicts, and re-chains the onboarding migration to `20261215_0020_onboarding`
(`down_revision = "20261215_0019_bd123"`) so `alembic heads` is a single linear head again.
Scope: FEATURE_RESEARCH §7.1 (Onboarding Goal Setting Flow) and §1.3 (Career Path Templates) for BD-117.

## What changed

- **Curated career template catalog** (`apps/api/src/services/roadmap/career_templates.py`):
  four deterministic templates (`backend-engineer`, `ai-engineer`, `full-stack`,
  `data-scientist`) with ordered phases, structured topics, prerequisite edges,
  estimated minutes, level-derived known skills, template background outline, and
  onboarding/template-to-`RoadmapRequest` mapping. 15/30/60 minutes per day map to
  allowed half-hour weekly capacity (2.0/3.5/7.0 h/week) while exact minutes are
  persisted separately. The catalog validates phase/topic coverage and prerequisite
  acyclicity at import.
- **Additive persistence** (`apps/api/src/models/onboarding.py`,
  `apps/api/alembic/versions/20261215_0020_onboarding_career_templates.py`):
  `user_onboarding_profiles` stores status (`in_progress|completed|skipped`), goal,
  level, minutes per day, optional template id, linked roadmap job/workspace, and
  timestamps with check constraints and cascade/set-null foreign keys. The migration
  is idempotent and reversible; its stored revision id is `20261215_0020_onboarding`
  (the descriptive suffix is in the filename, keeping the id within Alembic's
  default 32-character `alembic_version.version_num` column). It is chained after
  the latest stage migration `20261215_0019_bd123`
  (`down_revision = "20261215_0019_bd123"`), so `alembic heads` is single-head on the
  merged branch.
- **Provenance** (`apps/api/src/schemas/curriculum.py`,
  `apps/api/src/services/roadmap/generator_request.py`): optional
  `career_template_id` flows through `RoadmapRequest`, `roadmap_jobs.request`, the
  normalized `LearningProfile`, and published `roadmaps.profile`. Unknown template
  ids are rejected loudly with `CAREER_TEMPLATE_UNKNOWN` (422), never dropped.
- **Authenticated APIs** (`apps/api/src/routers/onboarding.py`,
  `apps/api/src/services/roadmap/onboarding.py`, `apps/api/src/schemas/onboarding.py`):
  - `GET /api/v1/career-templates` and `GET /api/v1/career-templates/{id}` (404
    `CAREER_TEMPLATE_NOT_FOUND` for unknown ids);
  - `POST /api/v1/career-templates/{id}/roadmap` (Idempotency-Key;
    create+start one transactionally linked generation job; links onboarding
    provenance only when the profile is not already completed);
  - `GET /api/v1/onboarding`, `POST /api/v1/onboarding` (Idempotency-Key; creates and
    starts the real generation job in the same transaction), and
    `POST /api/v1/onboarding/skip` (persisted, idempotent, never downgrades a
    completed profile).
  `needsOnboarding` is true only when the account has no onboarding row and no owned
  roadmap (workspace existence is deliberately not used because registration
  auto-provisions a workspace). Conflicts (`ACTIVE_JOB_EXISTS`,
  `IDEMPOTENCY_MISMATCH`) and validation failures roll back so no orphan onboarding
  row or unstarted job remains. Completion synchronizes the linked workspace id and
  status from the owned job.
- **Web flow and routes** (`apps/web/src/app/onboarding/page.tsx`,
  `apps/web/src/app/templates/page.tsx`, `apps/web/src/components/onboarding/OnboardingFlow.tsx`,
  `apps/web/src/components/templates/CareerTemplatesView.tsx`,
  `apps/web/src/components/roadmap/JobGenerationPanel.tsx`,
  `apps/web/src/lib/onboarding.ts`, `apps/web/src/lib/onboardingApi.ts`,
  `apps/web/src/lib/urls.ts`, `apps/web/src/lib/roadmapTypes.ts`,
  `apps/web/src/lib/studioGeneration.ts`):
  - `/onboarding` (protected by existing middleware) implements the accessible
    3-question flow (goal with optional career template picker, level, minutes per
    day) with fieldsets/legends, labelled controls, `aria-live` progress/errors,
    focus management, review step, persisted Skip for now, and reload resume of the
    linked in-progress job. Submit watches the real job through
    `useRoadmapJob`/`JobStatus`/`JobActivity`; clarification answers, cancel, and
    retry use the existing job actions; completed jobs navigate to
    `buildWorkspaceUrl(workspaceId)`; `MODEL_NOT_CONFIGURED` shows the server error,
    retry, and settings/dashboard guidance without fabricating content.
  - `/templates` lists all four templates with phase/topic/prerequisite previews
    (textual, not color-only) and a generation form (level/time/optional goal) using
    the real template roadmap endpoint and job states; completed jobs navigate to the
    generated workspace where existing topic editing customizes the roadmap.
  - `buildDashboardUrl`, `buildOnboardingUrl`, and `buildCareerTemplatesUrl(id?)`
    are the only URL builders; routes and the optional `?template={id}` preview
    selection are documented in `docs/URL_DESIGN.md`.
  - `WorkspaceDashboard` redirects to `/onboarding` only on an explicit
    `needsOnboarding` response, fails open to the dashboard when status is
    unavailable, and adds Career templates navigation; completed/skipped users are
    not re-gated.
- **Tests added**: `apps/api/tests/test_career_templates.py` (catalog structure,
  mapping, provenance validation, auth, previews, all four template jobs,
  idempotency/conflict/rollback), `apps/api/tests/test_onboarding_flow.py` (auth,
  new-account state, skip persistence, validation/conflicts, mocked/scripted pipeline
  completion with published profile provenance, existing-user no-regate, honest
  `MODEL_NOT_CONFIGURED` failure and retry recovery),
  `apps/web/src/lib/__tests__/onboarding.test.ts`,
  `apps/web/src/components/onboarding/__tests__/onboarding-flow.test.tsx`,
  `apps/web/src/components/templates/__tests__/career-templates.test.tsx`, and
  `apps/web/src/components/workspace/__tests__/onboarding-gate.test.tsx`.

## Changed files (relative to `stage`)

- Backend: `apps/api/alembic/versions/20261215_0020_onboarding_career_templates.py`,
  `apps/api/src/main.py`, `apps/api/src/models/__init__.py`,
  `apps/api/src/models/onboarding.py`, `apps/api/src/routers/onboarding.py`,
  `apps/api/src/schemas/curriculum.py`, `apps/api/src/schemas/onboarding.py`,
  `apps/api/src/services/roadmap/career_templates.py`,
  `apps/api/src/services/roadmap/generator_request.py`,
  `apps/api/src/services/roadmap/onboarding.py`,
  `apps/api/tests/test_career_templates.py`,
  `apps/api/tests/test_onboarding_flow.py`.
- Web: `apps/web/src/app/onboarding/page.tsx`, `apps/web/src/app/templates/page.tsx`,
  `apps/web/src/components/onboarding/OnboardingFlow.tsx`,
  `apps/web/src/components/onboarding/__tests__/onboarding-flow.test.tsx`,
  `apps/web/src/components/roadmap/JobGenerationPanel.tsx`,
  `apps/web/src/components/templates/CareerTemplatesView.tsx`,
  `apps/web/src/components/templates/__tests__/career-templates.test.tsx`,
  `apps/web/src/components/workspace/WorkspaceDashboard.tsx`,
  `apps/web/src/components/workspace/__tests__/onboarding-gate.test.tsx`,
  `apps/web/src/components/workspace/__tests__/workspace-dashboard.test.tsx`,
  `apps/web/src/components/workspace/__tests__/workspace-management.test.tsx`,
  `apps/web/src/lib/__tests__/onboarding.test.ts`, `apps/web/src/lib/onboarding.ts`,
  `apps/web/src/lib/onboardingApi.ts`, `apps/web/src/lib/roadmapTypes.ts`,
  `apps/web/src/lib/studioGeneration.ts`, `apps/web/src/lib/urls.ts`.
- Docs: `docs/URL_DESIGN.md`, `docs/quality/feature-onboarding-templates-2026-12-15.md`.
- Branch also merges current `origin/stage` (round 1: `372eef2`, including BD-109
  teach-back, BD-114 code challenges, BD-116 study planner/digest, BD-113 active
  learning modes, and BD-110 mastery heatmap/depth; round 2: `efea16e`, including
  BD-119/BD-120/BD-122/BD-123 enterprise, social-learning, learning-stats,
  self-assessment, and debate/weekly-report migrations through `20261215_0019_bd123`)
  and re-chains the migration after the latest stage head. Round-2 merge conflicts in
  `apps/api/src/models/__init__.py` (keeps both the stage `learning_stats` import and
  `UserOnboardingProfile`, with `__all__` retaining every stage entry plus the onboarding
  model) and the three migration-head tests were resolved to the single new head
  `20261215_0020_onboarding`; the cleanly merged `test_social_learning_migration.py` and
  `test_debate_weekly_report_migration.py` head assertions were updated to the same head.
  No stage imports/exports/routes were dropped. No shared status docs were edited.

## Commands and results

Backend focused tests (isolated `graphmind_bd117_test`, post-merge/re-chain):

```sh
ENVIRONMENT=test DATABASE_URL="postgresql+asyncpg://balveerd@localhost:5432/graphmind_bd117_test" \
  /Users/balveerd/Projects/AI/GraphMind/.venv/bin/python -m pytest \
  apps/api/tests/test_career_templates.py apps/api/tests/test_onboarding_flow.py -q
```

Result: **21 passed** (7.73s) on the merged/re-chained branch (`9344fd9`). The same
focused suite passed on the pre-merge commit (**21 passed**, 36.26s).

Stage migration head assertions after re-chain (isolated `graphmind_bd117_test`):

```sh
ENVIRONMENT=test DATABASE_URL="postgresql+asyncpg://balveerd@localhost:5432/graphmind_bd117_test" \
  /Users/balveerd/Projects/AI/GraphMind/.venv/bin/python -m pytest \
  apps/api/tests/test_challenge_migration.py \
  apps/api/tests/test_study_planner_migration.py \
  apps/api/tests/test_teach_back_migration.py -q
```

Result: **6 passed** (single-head assertions updated to the onboarding head).

Round-2 re-verification on `6ab622b` (isolated `graphmind_bd117_test`): the focused
BD-117 suite plus all five single-head migration suites
(`test_challenge_migration.py`, `test_study_planner_migration.py`,
`test_teach_back_migration.py`, `test_social_learning_migration.py`,
`test_debate_weekly_report_migration.py`) — **31 passed** (8.80s).

Backend roadmap regression (isolated `graphmind_bd117_test`):

```sh
ENVIRONMENT=test DATABASE_URL="postgresql+asyncpg://balveerd@localhost:5432/graphmind_bd117_test" \
  /Users/balveerd/Projects/AI/GraphMind/.venv/bin/python -m pytest apps/api/tests/roadmap -q
```

Result: **473 passed** on the feature commit (381.88s). A post-merge rerun running
in parallel with the full web suite reported **472 passed, 1 failed**
(`test_worker.py::test_expired_worker_discards_stage_after_new_fence`,
time-sensitive under heavy parallel load); rerunning that test alone passed
(**1 passed**, 43.09s). Round-2 re-verification on the `efea16e` merge: **491 passed**
(215.24s, suite grew with stage tests), no failures.

Migration round trip on an isolated `*_test` database
(`graphmind_bd117_migration_test`; metadata bootstrapped from models with the
owned `user_onboarding_profiles` table removed and stamped at stage head
`20261215_0019_bd123` in round 2; round 1 stamped `20261215_0013`):

```sh
ENVIRONMENT=test DATABASE_URL="postgresql+asyncpg://balveerd@localhost:5432/graphmind_bd117_migration_test" \
  /Users/balveerd/Projects/AI/GraphMind/.venv/bin/python -m alembic -c alembic.ini heads
ENVIRONMENT=test DATABASE_URL="postgresql+asyncpg://balveerd@localhost:5432/graphmind_bd117_migration_test" \
  /Users/balveerd/Projects/AI/GraphMind/.venv/bin/python -m alembic -c alembic.ini upgrade head
ENVIRONMENT=test DATABASE_URL="postgresql+asyncpg://balveerd@localhost:5432/graphmind_bd117_migration_test" \
  /Users/balveerd/Projects/AI/GraphMind/.venv/bin/python -m alembic -c alembic.ini downgrade -1
ENVIRONMENT=test DATABASE_URL="postgresql+asyncpg://balveerd@localhost:5432/graphmind_bd117_migration_test" \
  /Users/balveerd/Projects/AI/GraphMind/.venv/bin/python -m alembic -c alembic.ini upgrade head
```

Result: single head **`20261215_0020_onboarding (head)`**; `upgrade head` ran
`20261215_0019_bd123 -> 20261215_0020_onboarding` and created
`user_onboarding_profiles`; `downgrade -1` ran
`20261215_0020_onboarding -> 20261215_0019_bd123` and removed the table; the second
`upgrade head` recreated `user_onboarding_profiles` with all 7 check/foreign-key
constraints (12 constraints total including PK/unique).
(Round 1 result was the analogous `20261215_0013 -> 20261215_0014_onboarding` trip.)

Ruff:

```sh
/Users/balveerd/Projects/AI/GraphMind/.venv/bin/ruff check apps/api/src \
  apps/api/tests/test_career_templates.py apps/api/tests/test_onboarding_flow.py \
  apps/api/tests/test_challenge_migration.py apps/api/tests/test_study_planner_migration.py \
  apps/api/tests/test_teach_back_migration.py apps/api/src/main.py apps/api/src/models/__init__.py \
  apps/api/tests/test_social_learning_migration.py \
  apps/api/tests/test_debate_weekly_report_migration.py \
  apps/api/alembic/versions/20261215_0020_onboarding_career_templates.py
```

Result: **All checks passed.**

Web focused tests (`apps/web`):

```sh
pnpm --filter @graphmind/web exec vitest run \
  src/lib/__tests__/onboarding.test.ts \
  src/components/onboarding/__tests__/onboarding-flow.test.tsx \
  src/components/templates/__tests__/career-templates.test.tsx \
  src/components/workspace/__tests__/onboarding-gate.test.tsx \
  src/components/workspace/__tests__/workspace-dashboard.test.tsx \
  src/components/workspace/__tests__/workspace-management.test.tsx
```

Result: **6 files passed, 30 tests passed** on the post-merge branch (`9344fd9`),
including axe accessibility checks for the onboarding and template preview
surfaces. The four BD-117-only files passed **4 files / 20 tests** pre-merge.
Round-2 re-verification on `6ab622b` reproduced **6 files / 30 tests passed**;
typecheck, lint (pre-existing warnings only), and production build all passed with
`/onboarding` and `/templates` prerendered.

Web full test suite: **135 files passed, 742 tests passed** on the feature commit
(pre-merge). Post-merge targeted verification including the merged teach-back test
file: **5 files passed, 28 tests passed**. A post-merge full-suite run reported
**134 files passed, 2 failed** (`PreferencesContext.test.tsx` dark-class assertion
and `chat-container.test.tsx` "Your first message" label lookup); both failing files
passed in isolation (**27 tests passed**), and neither failure touches BD-117
onboarding/templates code (the merged stage commit also changed chat/canvas files).
The pre-merge full suite and focused post-merge runs are the BD-117 gating evidence.

Web typecheck:

```sh
pnpm --filter @graphmind/web typecheck
```

Result: **passed** (no errors).

Web lint:

```sh
pnpm --filter @graphmind/web lint
```

Result: **passed** with only pre-existing warnings in unrelated files (no errors).

Web production build:

```sh
pnpm --filter @graphmind/web build
```

Result: **passed** on the post-merge branch; Next.js prerendered `/onboarding`
(4.63 kB) and `/templates` (3.67 kB) routes alongside the existing routes
(including `/w/[workspaceId]/planner` from stage).

## Limitations

- No live provider, search, deployment, or external spend was used. Backend tests
  use deterministic scripted/checkpoint fixtures and a configured-absent provider to
  verify completion and the honest `MODEL_NOT_CONFIGURED` failure/retry path; they do
  not claim live generation quality.
- A new account still receives the existing auto-provisioned blank workspace from
  registration; onboarding creates/launches the first roadmap job and links its
  generated workspace. Onboarding status is derived from onboarding rows plus owned
  roadmaps, never raw workspace existence.
- The exact 15/30/60 minutes-per-day answer is persisted, while roadmap requests use
  the existing schema's half-hour weekly capacity (2.0/3.5/7.0 h/week) because 1.75
  h/week is not representable in `hours_per_week`.
- The migration's stored revision id is `20261215_0020_onboarding` to fit
  Alembic's default 32-character `alembic_version.version_num`; the full
  descriptive name remains in the filename. `graphmind_migration_test` was being
  used concurrently by other tasks, so migration verification used dedicated
  isolated `graphmind_bd117_migration_test`.
- Browser-only visual judgment (pixel layout, contrast under real paint, real
  screen-reader output, touch/dark-mode visual checks) remains manual; automated
  coverage is jsdom component interaction, structural token checks, and axe rules.
- Template customization after generation intentionally reuses the existing roadmap
  workspace topic editor/brief drawer; no new editor, canvas, public template
  publishing, or fork/share surface was added.
- Shared status documents (`docs/ROADMAP.md`, `docs/PRD.md`,
  `docs/integration/HANDOFF.md`, `docs/integration/LEARNING_STUDIO_BACKLOG.md`) were
  not edited; BD-130 owns final reconciliation.
