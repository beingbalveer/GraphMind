# Feature evidence — Learning Dashboard & Streak Consistency Tracker (BD-111)

- Date: 15 December 2026
- Branch: `agent/coder/bd-111`
- Base: `3c6da992fe0894d3c4f96fa943e89adc18c6415e` (on top of `stage` at `24d4801508fde8f241a1e262b6ea0b52b8b1f885`)
- Merge target: `stage`
- Feature scope: FEATURE_RESEARCH §3.2 Daily & Weekly Learning Dashboard and §3.3 Streak & Consistency Tracker.
- Migration: `20261215_0010_add_learning_stats.py` (revision `20261215_0010`, down_revision `20261016_0009`). Fetched `origin/stage` before handoff; `stage` had not advanced, and `alembic heads` reports exactly `20261215_0010 (head)`.

## Changed files

Backend:
- `apps/api/src/models/learning_stats.py` — new additive models (`LearningActivityEvent`, `FlashcardReviewState`, `LearningStreak`, `StreakFreeze`) using uniquely prefixed `learning_stats_*` tables.
- `apps/api/src/models/__init__.py` — register the new models.
- `apps/api/src/schemas/learning_stats.py` — camelCase Pydantic request/response schemas.
- `apps/api/src/services/learning_stats_service.py` — persisted dashboard aggregation, idempotent activity recording, flashcard review schedule updates, UTC streak state machine (`active`/`at_risk`/`frozen`/`broken`), and once-per-ISO-week freeze logic.
- `apps/api/src/routers/learning_stats.py` — authorized endpoints under `/api/v1/workspaces/{workspace_id}/learning-stats`.
- `apps/api/src/main.py` — include the router.
- `apps/api/alembic/versions/20261215_0010_add_learning_stats.py` — additive, idempotent, reversible migration.
- `apps/api/tests/test_learning_stats.py` — service, endpoint, RBAC, idempotency, streak/freeze, dashboard aggregation, and migration tests.

Frontend:
- `apps/web/src/lib/urls.ts` — add `buildLearningStatsUrl(workspaceId)` → `/w/{workspaceId}/stats`.
- `apps/web/src/lib/learningStatsApi.ts` — typed API client for dashboard, activity, flashcard review, and streak freeze.
- `apps/web/src/app/w/[workspaceId]/stats/page.tsx` — canonical route shell and metadata.
- `apps/web/src/app/w/[workspaceId]/layout.tsx` — parse `stats` view mode.
- `apps/web/src/components/layout/StatsHeader.tsx` — dedicated 52px header with back-to-chat/workspace behavior.
- `apps/web/src/components/layout/Navbar.tsx` — export `StatsHeader`.
- `apps/web/src/components/layout/MainHeader.tsx` — extend `ViewMode` with `stats`.
- `apps/web/src/components/chat/ChatContainer.tsx` — render stats view, sidebar/header/back navigation wiring, and exploration tracking (`node_explored`) when opening chats/lessons/canvas nodes.
- `apps/web/src/components/chat/ChatSidebar.tsx` — Learning Stats navigation entry with active state.
- `apps/web/src/components/chat/QuizCard.tsx` — record `quiz_completed` activity alongside concept mastery feedback.
- `apps/web/src/components/flashcards/FlashcardModal.tsx` — persist confidence ratings through the review endpoint and surface save failures honestly.
- `apps/web/src/components/stats/LearningStatsView.tsx` — dashboard, contribution-style 12-week consistency grid with accessible summary table/text alternative, mastery movement, due/overdue counts, streak states, and freeze control.
- `apps/web/src/components/stats/__tests__/learning-stats-view.test.tsx` — rendering, empty/error states, streak states, freeze success/conflict, accessibility, header/nav, design contract checks.
- `apps/web/src/components/flashcards/__tests__/flashcard-modal.test.tsx` — persisted review test and failure surfacing.
- `apps/web/src/components/layout/__tests__/routing-and-state.test.tsx` — canonical stats URL and layout parse check.
- `apps/web/src/components/chat/__tests__/chat-sidebar.test.tsx` — Learning Stats sidebar entry/active state test.
- `apps/web/src/components/chat/__tests__/cross-surface-learning.test.tsx` — quiz completion activity recording assertion.

Docs:
- `docs/URL_DESIGN.md` — added canonical `/w/{workspaceId}/stats` route row.
- `docs/quality/feature-learning-dashboard-streaks-2026-12-15.md` — this evidence record.

## Commands and results actually run

Backend focused + regression (isolated dedicated test DB `graphmind_bd111_test`):
```
ENVIRONMENT=test DATABASE_URL="postgresql+asyncpg://balveerd@localhost:5432/graphmind_bd111_test" \
PYTHONPATH=apps/api/src:packages/ai-core/src \
/Users/balveerd/Projects/AI/GraphMind/.venv/bin/python -m pytest \
  apps/api/tests/test_learning_stats.py \
  apps/api/tests/test_test_database_guard.py \
  apps/api/tests/test_mastery_service.py \
  apps/api/tests/test_flashcard_endpoints.py \
  apps/api/tests/test_flashcard_cascade.py -q
```
Result: `22 passed, 1 warning` (pre-existing Starlette `HTTP_422_UNPROCESSABLE_ENTITY` deprecation warning from `test_flashcard_endpoints.py`).

Plan's shared test-DB focused command was also re-run after renaming tables to avoid collisions:
```
ENVIRONMENT=test DATABASE_URL="postgresql+asyncpg://balveerd@localhost:5432/graphmind_codex_roadmap_test" \
PYTHONPATH=apps/api/src:packages/ai-core/src \
/Users/balveerd/Projects/AI/GraphMind/.venv/bin/python -m pytest \
  apps/api/tests/test_learning_stats.py apps/api/tests/test_test_database_guard.py -q
```
Result: `14 passed`.

Lint / migration head:
```
/Users/balveerd/Projects/AI/GraphMind/.venv/bin/ruff check \
  apps/api/src/models/learning_stats.py apps/api/src/schemas/learning_stats.py \
  apps/api/src/services/learning_stats_service.py apps/api/src/routers/learning_stats.py \
  apps/api/tests/test_learning_stats.py apps/api/alembic/versions/20261215_0010_add_learning_stats.py
# Result: All checks passed!

ENVIRONMENT=test DATABASE_URL="postgresql+asyncpg://balveerd@localhost:5432/graphmind_bd111_test" \
PYTHONPATH=apps/api/src:packages/ai-core/src \
/Users/balveerd/Projects/AI/GraphMind/.venv/bin/python -m alembic heads
# Result: 20261215_0010 (head)
```
The new migration test also runs upgrade twice (idempotent) and downgrade in an isolated rolled-back schema.

Frontend focused:
```
pnpm --filter @graphmind/web exec vitest run \
  src/components/stats/__tests__/learning-stats-view.test.tsx \
  src/components/flashcards/__tests__/flashcard-modal.test.tsx \
  src/components/layout/__tests__/routing-and-state.test.tsx
# Result: 3 files passed, 26 tests passed
```
Additional focused runs for chat integration:
```
pnpm --filter @graphmind/web exec vitest run \
  src/components/chat/__tests__/chat-container.test.tsx \
  src/components/stats/__tests__/learning-stats-view.test.tsx \
  src/components/chat/__tests__/chat-sidebar.test.tsx
# Result: 3 files passed, 46 tests passed
```

Full web suite:
```
pnpm --filter @graphmind/web test
# Result: 132 test files passed, 735 tests passed
```

Typecheck:
```
pnpm --filter @graphmind/web typecheck
# Result: passed (tsc --noEmit)
```

Production build:
```
pnpm --filter @graphmind/web build
# Result: passed; route /w/[workspaceId]/stats present in route table.
# Existing unrelated lint warnings remain in GraphCanvas, MindMapEdge, ChatContainer, FileLibraryView, BranchPromotionModal.
```

## Behavior summary

- Dashboard aggregation is derived only from persisted rows: today's topics covered (distinct explored/quizzed subjects), questions asked (user-role nodes created today), flashcards reviewed (distinct persisted review events today), quizzes completed, 12-week consistency grid, mastery movement from concepts with recorded quiz feedback (`times_quizzed > 0`) reviewed in the current ISO week, due/overdue flashcard counts, and streak status.
- Meaningful actions are `node_explored`, `flashcard_reviewed`, and `quiz_completed`; repeated daily action posts are idempotent via a per-user/workspace dedupe key while flashcard review posts update the spaced-repetition schedule.
- Streak states: `active` (today qualifies), `at_risk` (yesterday qualifies, today not yet), `frozen` (a freeze protects yesterday's missed day), `broken` (no qualifying/frozen day adjacent to today). Freeze calls reject today/future with 422, already-qualified days and second freezes in the same ISO week with 409.
- Empty states show zero persisted metrics with an explicit “No learning activity yet” message; no seeded or demo data is displayed.
- RBAC reuses `require_workspace_read`/`require_workspace_write`: non-members receive 404, viewers can read but receive 403 on activity/review/freeze writes.

## Limitations

- All day and ISO-week boundaries are UTC; there is no per-user timezone setting yet.
- Mastery movement is computed from current concept rows (`last_reviewed_at` and `mastery_level` with `times_quizzed > 0`), not from a separate historical transition log.
- Unreviewed workspace flashcards count as due from their `created_at`; overdue means the effective due time was before today's UTC start.
- The weekly goal summary email remains out of scope (no email infrastructure); no live provider/search calls were made.
- Verification was automated (unit, API, component, migration, typecheck, build). No manual browser visual walkthrough or screenshot was performed in this run.
- Pre-existing build lint warnings in unrelated files were left untouched.
