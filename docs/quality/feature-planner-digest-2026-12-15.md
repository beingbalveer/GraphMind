# Study Session Planner & Daily Revision Digest — 2026-12-15

Branch: `agent/coder/bd-116` (targets `stage`; merged `origin/stage` at
`fed8cf7` — includes BD-109 teach-back and BD-114 code-challenge nodes).
Issue: BD-116.

## What changed

### Backend

- `apps/api/src/models/study_planner.py` — new user/workspace-scoped ORM models:
  `study_plans`, `study_plan_items`, `daily_revision_digests` (unique
  `user_id + workspace_id + digest_date`), and `digest_outbox_messages`
  (unique `digest_id`, queued mock email payload).
- `apps/api/src/models/__init__.py` — registers the new models for metadata and
  Alembic alongside stage models (`challenge`, `teach_back`).
- `apps/api/alembic/versions/20261215_0012_add_study_planner_and_digest.py` —
  additive migration from `20261215_0011` (after teach-back `0010` and
  code-challenge `0011` on `stage`) with idempotent guards, constraints,
  indexes, and reversible downgrade.
- `apps/api/tests/test_teach_back_migration.py` and
  `apps/api/tests/test_challenge_migration.py` — head assertion advanced to the
  new single linear head `20261215_0012`.
- `apps/api/src/schemas/study_planner.py` — camelCase Pydantic request/response
  contracts for plans, plan items, digest payloads (concepts, quiz, insight),
  and digest responses.
- `apps/api/src/services/study_planner_service.py` — deterministic planner
  grounded in persisted workspace state:
  - validates/defaults available minutes (5–240) from
    `UserPreferences.default_study_hours` (`round(hours * 60 / 7)` clamped);
  - selects due concepts/flashcards, recent assistant lessons, quiz history or
    concept quiz targets, and the next roadmap topic (or an unexplored concept);
  - allocates durations so total scheduled minutes never exceed the budget;
  - excludes other workspace members' private topic-lesson chats;
  - persists plans and supports idempotent check-off/completion.
- `apps/api/src/services/digest_service.py` — deterministic get-or-create daily
  digest per UTC day: up to 3 due concepts, one quiz built from recent persisted
  flashcards/concepts with deterministic options or reveal mode, and one
  templated connecting insight from two workspace concepts. Email-ready output is
  queued exactly once through the `DigestOutbox` abstraction
  (`QueuedDigestOutbox`/`MockDigestOutbox`) as a `queued` row and never sends
  email or makes network calls. Dismiss is idempotent.
- `apps/api/src/routers/study_planner.py` — authenticated workspace-scoped APIs
  under `/api/v1/workspaces/{workspace_id}`:
  - `POST /study-plans`, `GET /study-plans/latest`,
    `PATCH /study-plans/{plan_id}`,
    `PATCH /study-plans/{plan_id}/items/{item_id}`;
  - `GET /digest/today`, `POST /digest/today/dismiss`;
  - uses existing read/write workspace guards plus explicit `user_id` ownership
    filters on every plan/digest query.
- `apps/api/src/main.py` — includes the new router (merged `stage` keeps both
  `study_planner` and `teach_back`/`challenges` registrations).

### Frontend

- `apps/web/src/lib/plannerApi.ts` — typed API client and preference-derived
  daily-minute helper.
- `apps/web/src/lib/urls.ts` — additive `buildPlannerUrl` canonical route helper.
- `apps/web/src/app/w/[workspaceId]/planner/page.tsx` and
  `apps/web/src/app/w/[workspaceId]/layout.tsx` — canonical `/w/{id}/planner`
  route and view-mode parsing.
- `apps/web/src/components/planner/StudyPlannerView.tsx` — minutes input with
  quick picks, generate/regenerate, restored latest plan, progress summary,
  optimistic check-off/completion with error rollback, honest empty states, and
  real deep links/lesson launch buttons using `@/lib/urls` helpers.
- `apps/web/src/components/planner/DigestDrawer.tsx` — header/sidebar bell
  (`DigestBell`) with unread dot, shared `Drawer` content for concepts, an
  interactive deterministic quiz, connecting insight, dismiss action, retryable
  error state, and server-backed dismissed state.
- `apps/web/src/components/layout/PlannerHeader.tsx` (exported from
  `Navbar.tsx`) and `MainHeader.tsx` — `planner` view mode and dedicated 52px
  header.
- `apps/web/src/components/chat/ChatSidebar.tsx` — Study Planner navigation item
  and digest bell in the sidebar header.
- `apps/web/src/components/chat/ChatContainer.tsx` — mounts the planner view,
  header, route-mode sync, and sidebar entry without redirecting away from
  `/w/{id}/planner`.
- `docs/URL_DESIGN.md` — registers additive `/w/{workspaceId}/planner` route.

### Tests added

- `apps/api/tests/test_study_planner.py` — grounding, budget caps, persistence,
  check-off/completion, preference default, validation bounds, empty workspace,
  user/workspace isolation + RBAC, roadmap next-topic reuse, private lesson
  non-leakage.
- `apps/api/tests/test_daily_digest.py` — deterministic idempotent digest,
  grounded quiz/insight, queued outbox exactly once, idempotent dismiss,
  preference-derived minutes, honest empty state, user/workspace scoping + RBAC,
  UTC daily rotation, outbox per day.
- `apps/api/tests/test_study_planner_migration.py` — migration linear-head
  linkage, idempotent upgrade, constraints/indexes, inserts, and downgrade.
- `apps/web/src/components/chat/__tests__/study-planner.test.tsx` — planner
  restore/check-off/complete/regenerate/deep-link/lesson-start/empty/error
  rollback; digest bell/quiz/dismiss/unread dot/retry/reveal mode.
- `apps/web/src/lib/__tests__/urls.test.ts` — `buildPlannerUrl` coverage.

## Commands and results

All backend test commands ran with `ENVIRONMENT=test` against isolated
`graphmind_bd116_test` (a dedicated `*_test` database created for this branch so
parallel agent runs sharing `graphmind_codex_roadmap_test` could not clean up
the workspace fixtures mid-run). No live provider or network calls were made.

```bash
ENVIRONMENT=test DATABASE_URL="postgresql+asyncpg://balveerd@localhost:5432/graphmind_bd116_test" \
  /Users/balveerd/Projects/AI/GraphMind/.venv/bin/python -m pytest \
  apps/api/tests/test_study_planner.py apps/api/tests/test_daily_digest.py \
  apps/api/tests/test_study_planner_migration.py apps/api/tests/test_teach_back_migration.py \
  apps/api/tests/test_challenge_migration.py apps/api/tests/test_test_database_guard.py \
  apps/api/tests/test_user_preferences.py -q
# 25 passed (post-merge)
```

```bash
/Users/balveerd/Projects/AI/GraphMind/.venv/bin/ruff check \
  apps/api/src/models/study_planner.py apps/api/src/schemas/study_planner.py \
  apps/api/src/services/study_planner_service.py apps/api/src/services/digest_service.py \
  apps/api/src/routers/study_planner.py apps/api/src/models/__init__.py apps/api/src/main.py \
  apps/api/tests/test_study_planner.py apps/api/tests/test_daily_digest.py \
  apps/api/tests/test_study_planner_migration.py apps/api/tests/test_teach_back_migration.py \
  apps/api/tests/test_challenge_migration.py \
  apps/api/alembic/versions/20261215_0012_add_study_planner_and_digest.py
# All checks passed
```

```bash
/Users/balveerd/Projects/AI/GraphMind/.venv/bin/python -m mypy \
  apps/api/src/models/study_planner.py apps/api/src/schemas/study_planner.py \
  apps/api/src/services/study_planner_service.py apps/api/src/services/digest_service.py \
  apps/api/src/routers/study_planner.py
# Success: no issues found in 5 source files
```

Migration roundtrip on isolated `graphmind_bd116_migration_test` (post-merge
prior schema metadata bootstrapped with the four owned tables removed and
stamped at `20261215_0011`; ran via `python -m alembic` because the shared
virtualenv's console-script shebang points at a stale path):

```text
alembic upgrade head    -> upgrade 20261215_0011 -> 20261215_0012
                           study_plans, study_plan_items, daily_revision_digests, digest_outbox_messages exist
alembic downgrade -1    -> downgrade 20261215_0012 -> 20261215_0011
                           0 owned tables remain
alembic upgrade head    -> upgrade 20261215_0011 -> 20261215_0012 (recreated)
alembic heads           -> 20261215_0012 (head)   # single linear head after 0010 teach-back and 0011 code-challenges
```

```bash
cd apps/web && ./node_modules/.bin/vitest run \
  src/components/chat/__tests__/study-planner.test.tsx src/lib/__tests__/urls.test.ts \
  src/components/chat/__tests__/chat-container.test.tsx
# post-merge targeted: study-planner 5 + urls 2 passed; chat-container 24 passed
# (one study-planner test hit the 30s default timeout while the shared host load
# average was >300 from parallel agent test runs; rerunning targeted with
# --testTimeout=120000 passed 7/7 and the full suite below passed it in 739ms)

cd apps/web && ./node_modules/.bin/vitest run \
  src/components/chat/__tests__/chat-sidebar.test.tsx \
  src/components/layout/__tests__/main-header.test.tsx \
  src/components/layout/__tests__/responsive-shell.test.tsx \
  src/components/layout/__tests__/shell-verification.test.tsx
# 4 files, 28 tests passed

cd apps/web && ./node_modules/.bin/vitest run
# post-merge full suite: 136 files, 750 passed / 1 failed
# failed test: chat-container.test.tsx > "excludes the protected anchor and
# returns to roadmap landing after deleting the last visible chat" (timing
# flake under full-suite load; it passed standalone immediately afterward and
# chat-container.test.tsx passed all 24 standalone)

cd apps/web && ./node_modules/.bin/tsc --noEmit
# passed (no output)

cd apps/web && ./node_modules/.bin/next build
# production build succeeded; /w/[workspaceId]/planner route generated
```

(Frontend commands used the pre-installed workspace `node_modules` from
`/Users/balveerd/Projects/AI/GraphMind` temporarily symlinked into the worktree;
the symlinks were removed before committing.)

## Limitations

- No live email/SMTP, push, browser notifications, or external network calls:
  the outbox is a mock/DB-only `queued` implementation with deterministic
  templates, as required.
- The current checkout has no FSRS/review-state schema (BD-107 is unmerged), so
  due review selection is isolated in `load_due_concepts`/flashcard recency and
  falls back to persisted concept mastery, confidence, quiz counts, and
  recency; a future FSRS adapter can replace that helper.
- Digest days are UTC calendar dates; preferences provide the daily-minute
  default only and never expose another member's private lesson nodes,
  flashcards, plans, or digests.
- Planner and digest generation are deterministic and do not call an LLM.
- Migration 0012 expects the existing base schema from the prior linear chain
  (the same assumption as the preceding migrations in this repo); it was
  round-tripped on the isolated migration database after merging `stage`.
- No shared status files (`docs/ROADMAP.md`, `docs/PRD.md`,
  `docs/integration/HANDOFF.md`, `docs/integration/LEARNING_STUDIO_BACKLOG.md`)
  were edited; final reconciliation remains BD-130.
