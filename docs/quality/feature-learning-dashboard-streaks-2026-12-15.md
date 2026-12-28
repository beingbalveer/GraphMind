# Feature evidence — Learning Dashboard & Streak Consistency Tracker (BD-111)

- Date: 15 December 2026 (migration re-chain verified 16 December 2026)
- Branch: `agent/coder/bd-111-527550dd39ef` (task worktree branch; delivered/pushed to `origin/agent/coder/bd-111`; prior review-fix heads `c460ff5`, `ed9f2ad`, implementation commit `6166f62`)
- Base: `stage` merged at `44a349a` (earlier merges `a57dc68`, `372eef2`; original branch baseline `3c6da99` on `stage` `24d4801`; implementation commit `6166f62`)
- Merge target: `stage`
- Feature scope: FEATURE_RESEARCH §3.2 Daily & Weekly Learning Dashboard and §3.3 Streak & Consistency Tracker.
- Migration: `20261215_0017_add_learning_stats.py` (revision `20261215_0017`, down_revision `20261215_0016`). Current `origin/stage` (`44a349a`) owns `20261215_0015_add_social_learning.py` and `20261215_0016_expand_canvas_topology_key.py`; re-chained the learning-stats migration after that head and `alembic heads` reports exactly `20261215_0017 (head)`.

## Review findings addressed

### Round 3 (merge + re-chain against current stage, blocked-recovery routing)

- **Alembic revision collision with stage:** `origin/stage` (`44a349a`) already owned `20261215_0015_add_social_learning.py` and `20261215_0016_expand_canvas_topology_key.py`, colliding with the branch's `20261215_0015_add_learning_stats.py`. Merged `origin/stage` (`44a349a`) into the task branch, renamed/re-chained the migration to `20261215_0017_add_learning_stats.py` (`revision = "20261215_0017"`, `down_revision = "20261215_0016"`), updated `test_learning_stats.py` migration path/revision/down_revision assertions, and updated the global linear-head assertions in `test_teach_back_migration.py`, `test_challenge_migration.py`, `test_study_planner_migration.py`, and `test_social_learning_migration.py` to `["20261215_0017"]`.
- **Merge conflict in `ChatSidebar.tsx`:** resolved keeping both sides — both `BarChart3` and `Smartphone` icon imports, both `onOpenLearningStats`/`isStatsActive` and `onOpenMobileReview`/`isMobileReviewActive` props, `!isStatsActive` and `!isMobileReviewActive` in the `renderChatItem` active guard (alongside library/planner guards), and both the Learning Stats and Mobile Review navigation entries.
- **Verification on merged tree (`44a349a` + prior BD-111 head `c460ff5`):** `alembic heads` reports a single `20261215_0017 (head)`; isolated DB upgrade/downgrade/upgrade roundtrip creates and removes the four `learning_stats_*` tables; focused migration/learning-stats tests pass; full backend suite passes; ruff passes; full web suite, typecheck, and production build pass.

### Round 2 (earlier migration re-chain, superseded by Round 3)

- **Alembic revision collision with stage:** `origin/stage` (`a57dc68`) at that time owned `20261215_0014_add_canvas_view_state.py`, colliding with the branch's earlier `20261215_0014_add_learning_stats.py`. Merged `a57dc68`, re-chained the migration to `20261215_0015` then, and updated head assertions. Superseded by the Round 3 re-chain to `20261215_0017` after later stage merges.

### Round 1 (behavioral findings)

- **Freeze could be used with no streak to protect:** `can_use_freeze` and `use_streak_freeze` now require the missed target day's preceding UTC day to be qualifying or frozen. A fresh/empty user and a long-broken streak get `canUseFreeze=false`/no target, and direct freeze posts are rejected with 409 without changing state; explicit non-adjacent past dates are also rejected.
- **Not-due flashcard reviews qualified the streak/dashboard:** `record_flashcard_review` computes the effective due time (scheduled `due_at`, or card `created_at` when unreviewed) and records the `flashcard_reviewed` activity event only when the card was due at review time. Early reviews still update the spaced-repetition schedule but do not qualify the day. `POST /learning-stats/activity` now rejects `flashcard_reviewed` (422), requiring the dedicated review endpoint; frontend `LearningActivityType` mirrors this.
- **GET mutated streak rows:** `_compute_streak_status` computes in memory by default (`persist=False`) and only persists from write paths (`persist=True`), so dashboard reads are read-only for viewers.
- **Questions asked scope documented:** `NodeModel` has no per-user author column, so `questions_asked` is a workspace-wide count of user-role nodes created today (UTC); documented in the service and summary.

## Changed files

Backend:
- `apps/api/src/models/learning_stats.py` — new additive models (`LearningActivityEvent`, `FlashcardReviewState`, `LearningStreak`, `StreakFreeze`) using uniquely prefixed `learning_stats_*` tables.
- `apps/api/src/models/__init__.py` — register the new models (merged alongside stage models).
- `apps/api/src/schemas/learning_stats.py` — camelCase Pydantic request/response schemas; activity input allows `node_explored` and `quiz_completed`.
- `apps/api/src/services/learning_stats_service.py` — persisted dashboard aggregation, idempotent activity recording, due-aware flashcard review schedule updates, UTC streak state machine (`active`/`at_risk`/`frozen`/`broken`), protective once-per-ISO-week freeze logic, read-only status computation.
- `apps/api/src/routers/learning_stats.py` — authorized endpoints under `/api/v1/workspaces/{workspace_id}/learning-stats`.
- `apps/api/src/main.py` — include the router (merged alongside stage routers).
- `apps/api/alembic/versions/20261215_0017_add_learning_stats.py` — additive, idempotent, reversible migration re-chained after stage head `20261215_0016`.
- `apps/api/tests/test_learning_stats.py` — service, endpoint, RBAC, idempotency, streak/freeze protection, due-only review qualification, dashboard aggregation, and migration tests.
- `apps/api/tests/test_teach_back_migration.py`, `test_challenge_migration.py`, `test_study_planner_migration.py`, `test_social_learning_migration.py` — update global linear-head assertions to `20261215_0017` (after stage's `20261215_0016_expand_canvas_topology_key.py`).

Frontend:
- `apps/web/src/lib/urls.ts` — add `buildLearningStatsUrl(workspaceId)` → `/w/{workspaceId}/stats` (kept stage `buildPlannerUrl`).
- `apps/web/src/lib/learningStatsApi.ts` — typed API client for dashboard, activity, flashcard review, and streak freeze.
- `apps/web/src/app/w/[workspaceId]/stats/page.tsx` — canonical route shell and metadata.
- `apps/web/src/app/w/[workspaceId]/layout.tsx` — parse `stats` view mode (kept stage `planner`).
- `apps/web/src/components/layout/StatsHeader.tsx` — dedicated 52px header with back-to-chat/workspace behavior.
- `apps/web/src/components/layout/Navbar.tsx` — export `StatsHeader` (kept stage `PlannerHeader`).
- `apps/web/src/components/layout/MainHeader.tsx` — extend `ViewMode` with `stats` (kept stage `planner`).
- `apps/web/src/components/chat/ChatContainer.tsx` — render stats view, sidebar/header/back navigation wiring, exploration tracking (`node_explored`) when opening chats/lessons/canvas nodes; merged with stage planner/socratic/challenge/discovery changes.
- `apps/web/src/components/chat/ChatSidebar.tsx` — Learning Stats navigation entry with active state, merged with stage Study Planner and Mobile Review entries/imports/guards.
- `apps/web/src/components/chat/QuizCard.tsx` — record `quiz_completed` activity alongside concept mastery feedback.
- `apps/web/src/components/flashcards/FlashcardModal.tsx` — persist confidence ratings through the review endpoint and surface save failures honestly.
- `apps/web/src/components/stats/LearningStatsView.tsx` — dashboard, contribution-style 12-week consistency grid with accessible summary table/text alternative, mastery movement, due/overdue counts, streak states, and freeze control.
- `apps/web/src/components/stats/__tests__/learning-stats-view.test.tsx` — rendering, empty/error states, streak states, freeze success/conflict, accessibility, header/nav, design contract checks.
- `apps/web/src/components/flashcards/__tests__/flashcard-modal.test.tsx` — persisted review test and failure surfacing.
- `apps/web/src/components/layout/__tests__/routing-and-state.test.tsx` — canonical stats URL and layout parse check.
- `apps/web/src/components/chat/__tests__/chat-sidebar.test.tsx` — Learning Stats sidebar entry/active state test.
- `apps/web/src/components/chat/__tests__/cross-surface-learning.test.tsx` — quiz completion activity recording assertion.

Docs:
- `docs/URL_DESIGN.md` — added canonical `/w/{workspaceId}/stats` route row alongside stage `/planner` row.
- `docs/quality/feature-learning-dashboard-streaks-2026-12-15.md` — this evidence record.

## Commands and results actually run

All commands below were run on the merged tree (stage `44a349a` + prior BD-111 head `c460ff5` + migration re-chain and conflict resolution) on branch `agent/coder/bd-111-527550dd39ef`. Frontend dependencies were restored from the local store with `pnpm install --offline --frozen-lockfile`.

Backend migration + learning-stats tests (isolated fresh DB `graphmind_bd111_r4_test`):
```
ENVIRONMENT=test DATABASE_URL="postgresql+asyncpg://balveerd@localhost:5432/graphmind_bd111_r4_test" \
PYTHONPATH=apps/api/src:packages/ai-core/src \
/Users/balveerd/Projects/AI/GraphMind/.venv/bin/python -m pytest \
  apps/api/tests/test_teach_back_migration.py \
  apps/api/tests/test_challenge_migration.py \
  apps/api/tests/test_study_planner_migration.py \
  apps/api/tests/test_canvas_view_state_migration.py \
  apps/api/tests/test_social_learning_migration.py \
  apps/api/tests/test_canvas_topology_key_migration.py \
  apps/api/tests/test_learning_stats.py \
  apps/api/tests/test_test_database_guard.py -q
```
Result: `28 passed, 3 warnings` in 18.39s (pre-existing Alembic `path_separator` deprecation warnings).

Full backend suite (isolated fresh DB `graphmind_bd111_r4_full_test`):
```
ENVIRONMENT=test DATABASE_URL="postgresql+asyncpg://balveerd@localhost:5432/graphmind_bd111_r4_full_test" \
PYTHONPATH=apps/api/src:packages/ai-core/src \
/Users/balveerd/Projects/AI/GraphMind/.venv/bin/python -m pytest apps/api/tests -q
```
Result: `761 passed, 14 warnings` in 120.79s (only pre-existing deprecation warnings).

Lint:
```
/Users/balveerd/Projects/AI/GraphMind/.venv/bin/ruff check \
  apps/api/src/models/learning_stats.py apps/api/src/schemas/learning_stats.py \
  apps/api/src/services/learning_stats_service.py apps/api/src/routers/learning_stats.py \
  apps/api/tests/test_learning_stats.py \
  apps/api/alembic/versions/20261215_0017_add_learning_stats.py \
  apps/api/src/main.py apps/api/src/models/__init__.py \
  apps/api/tests/test_teach_back_migration.py \
  apps/api/tests/test_challenge_migration.py \
  apps/api/tests/test_study_planner_migration.py \
  apps/api/tests/test_social_learning_migration.py
```
Result: `All checks passed!`

Alembic single head:
```
/Users/balveerd/Projects/AI/GraphMind/.venv/bin/python -m alembic heads
# Result: 20261215_0017 (head)
```

Alembic CLI roundtrip on isolated DB `graphmind_bd111_r4_migrate_test` (metadata created via `Base.metadata.create_all`, the four `learning_stats_*` tables dropped, then stamped at `20261215_0016`):
```
alembic upgrade head             -> upgrade 20261215_0016 -> 20261215_0017; creates
                                    learning_stats_activity_events, learning_stats_flashcard_states,
                                    learning_stats_streak_freezes, learning_stats_streaks
alembic downgrade 20261215_0016  -> downgrade 20261215_0017 -> 20261215_0016; 0 owned tables remain
alembic upgrade head             -> upgrade 20261215_0016 -> 20261215_0017 (recreated)
alembic current                  -> 20261215_0017 (head)
```
The `test_learning_stats.py` migration test also runs upgrade twice (idempotent) and downgrade in an isolated rolled-back schema.

Frontend full suite:
```
pnpm --filter @graphmind/web test
# Result: 165 test files passed, 911 tests passed
```
Note: a first full web run hit one timing-sensitive failure in the pre-existing `src/context/__tests__/PreferencesContext.test.tsx` (dark-class assertion at line 71); that file passed alone (`3 passed`), and the standalone sequential full rerun above passed 165/911.

Typecheck:
```
pnpm --filter @graphmind/web typecheck
# Result: passed (tsc --noEmit)
```

Production build:
```
pnpm --filter @graphmind/web build
# Result: passed; `/w/[workspaceId]/stats` is present in the route table.
# Existing unrelated lint warnings remain (GraphCanvas, MindMapEdge, ChatContainer, FileLibraryView, BranchPromotionModal).
```

## Behavior summary

- Dashboard aggregation is derived only from persisted rows: today's topics covered (distinct explored/quizzed subjects), questions asked (workspace-wide user-role nodes created today, UTC), flashcards reviewed (distinct persisted due-review events today), quizzes completed, 12-week consistency grid, mastery movement from concepts with recorded quiz feedback (`times_quizzed > 0`) reviewed in the current ISO week, due/overdue flashcard counts, and streak status.
- Meaningful actions are `node_explored`, `flashcard_reviewed` (due reviews only, via the review endpoint), and `quiz_completed`; repeated daily action posts are idempotent via a per-user/workspace dedupe key while flashcard review posts update the spaced-repetition schedule.
- Streak states: `active` (today qualifies), `at_risk` (yesterday qualifies, today not yet), `frozen` (a freeze protects a missed day extending an existing streak), `broken` (no qualifying/frozen day adjacent to today). Freeze calls reject today/future with 422, already-qualified/frozen days, second freezes in the same ISO week, and non-protective days with 409. Freeze is only offered when yesterday is missed and the day before yesterday is qualifying or frozen.
- Empty states show zero persisted metrics with an explicit "No learning activity yet" message and freeze unavailable; no seeded or demo data is displayed.
- RBAC reuses `require_workspace_read`/`require_workspace_write`: non-members receive 404, viewers can read but receive 403 on activity/review/freeze writes.

## Limitations

- All day and ISO-week boundaries are UTC; there is no per-user timezone setting yet.
- `questions_asked` is workspace-wide because `NodeModel` has no per-user author column.
- Mastery movement is computed from current concept rows (`last_reviewed_at` and `mastery_level` with `times_quizzed > 0`), not from a separate historical transition log.
- Unreviewed workspace flashcards count as due from their `created_at`; overdue means the effective due time was before today's UTC start.
- Early (not-due) flashcard reviews update the review schedule but do not create a qualifying activity event.
- The weekly goal summary email remains out of scope (no email infrastructure); no live provider/search calls were made.
- Verification was automated (unit, API, component, migration, typecheck, build). No manual browser visual walkthrough or screenshot was performed in this run.
- Pre-existing build lint warnings in unrelated files were left untouched.
