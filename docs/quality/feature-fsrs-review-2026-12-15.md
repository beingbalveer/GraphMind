# FSRS Spaced Repetition, Review Queue & Decay Alerts — 2026-12-15

Branch: `agent/coder/bd-107` (targets `stage`). Issue: BD-107.

`origin/stage` advanced with BD-109 (`20261215_0010_add_teach_back_sessions.py`)
during verification. `origin/stage` was fetched and merged into this branch;
overlapping registry/canvas/chat/shared-type conflicts were resolved keeping both
features, our migration was renamed to unique revision `20261215_0011` and
re-chained after `20261215_0010`, and the prior teach-back linear-head test now
asserts a single head rather than pinning the head id.

## What changed

- **Persisted additive review state**
  - `apps/api/src/models/flashcard.py` — added `FlashcardReviewStateModel`
    (`flashcard_review_states`, one row per reviewed card with difficulty,
    stability, retrievability snapshot, due/last-review timestamps, reps,
    lapses, state, elapsed/scheduled days) and `FlashcardReviewModel`
    (`flashcard_reviews`, append-only rating history). Both cascade from
    `flashcards` and `workspaces`; existing `flashcards` columns are untouched.
  - `apps/api/src/models/__init__.py` — registers the new models.
  - `apps/api/alembic/versions/20261215_0011_add_flashcard_review_schedules.py` —
    idempotent additive migration re-chained after the merged `stage` migration
    `20261215_0010_add_teach_back_sessions.py` (`down_revision = "20261215_0010"`),
    indexes, check constraint on rating 1–4, and reversible downgrade.
- **Deterministic FSRS-5 scheduler**
  - `apps/api/src/services/fsrs.py` — pure scheduling module with documented
    FSRS-5 default weights (19), initial stability/difficulty per rating,
    difficulty mean-reversion and clamping 1–10, retrievability
    `R(t,S) = (1 + 19/81 · t/S)^-0.5`, interval at desired retention 0.90,
    success/failure/same-day stability updates, timezone-aware UTC `now`
    injection, parameterized weights, no fuzz. Again intervals are capped at
    one day and every interval is at least 10 minutes.
  - `apps/api/src/services/review_service.py` — summary, paginated due queue,
    transactional row-locked grading (state upsert + history append), stats,
    and decay-alert aggregation per source node including chat-root resolution
    and `curriculum_topic_origins.source_node_id` → `topicIds`.
  - `apps/api/src/schemas/review.py` — camelCase Pydantic request/response
    contracts (grade, queue, summary, grade result, stats, decay alerts).
  - `apps/api/src/dependencies.py` — injectable UTC `get_now` clock dependency.
  - `apps/api/src/routers/reviews.py`, `apps/api/src/main.py` — new
    `/api/v1/workspaces/{workspace_id}/reviews` endpoints: `GET /summary`,
    `GET /queue`, `POST /cards/{flashcard_id}/grade` (write), `GET /stats`,
    `GET /decay-alerts` (read). Viewer reads succeed and grading returns 403;
    non-members and unknown cards return 404.
- **Shared web types and API client**
  - `packages/shared/src/index.ts` — `ReviewRating`, `FlashcardSchedule`,
    `ReviewQueueCard`, `ReviewQueueResponse`, `ReviewSummary`,
    `ReviewGradeResponse`, `ReviewStats`, `DecayAlert`, `DecayAlertsResponse`.
  - `apps/web/src/lib/reviewApi.ts` — summary/queue/grade/stats/decay-alert
    client functions and `review-schedule-updated` event helper.
  - `apps/web/src/hooks/useReviewSummary.ts` — stale-guarded shared loader for
    sidebar counts and decay alerts, refreshed on grade events.
- **Review queue UI & navigation**
  - `apps/web/src/lib/urls.ts` — `buildReviewUrl(workspaceId)`.
  - `apps/web/src/app/w/[workspaceId]/review/page.tsx`,
    `apps/web/src/app/w/[workspaceId]/layout.tsx` — canonical
    `/w/{workspaceId}/review` route with `review` view mode.
  - `apps/web/src/components/layout/ReviewHeader.tsx`,
    `MainHeader.tsx`, `Navbar.tsx`, `ChatContainer.tsx` — shell wiring, live
    “Review Today” due count in `ChatSidebar`, read-only/side/rail behavior.
  - `apps/web/src/components/chat/ChatSidebar.tsx` — “Review Today” navigation
    entry with count badge and active state.
  - `apps/web/src/components/studio/StudioHeader.tsx` — optional Review nav tab
    behind `onOpenReview` + `reviewDueCount`; `studio-preview` fixture is not
    wired or changed.
  - `apps/web/src/components/reviews/ReviewWorkspaceView.tsx` — card front/back
    reveal, Again/Hard/Good/Easy grading, Space/Enter reveal and 1–4 shortcuts
    (ignored while typing or on native controls), overdue/due states, source
    deep-link, loading/error/retry/all-caught-up states, viewer 403 warning and
    disabled grading, `aria-live` feedback, semantic light/dark tokens.
- **Decay alerts UI**
  - `apps/web/src/components/reviews/ReviewBadge.tsx` — subtle shared warning
    badge.
  - `apps/web/src/components/reviews/DecayNudge.tsx` — dismissible daily nudge
    with canonical canvas deep link (or review-queue fallback); dismissal
    persists per workspace/day/alert fingerprint with `safeGetItem`/`safeSetItem`;
    no push/email notifications.
  - `apps/web/src/components/canvas/CanvasCard.tsx`,
    `ThreadGraphNode.tsx`, `GraphCanvas.tsx` — at-risk message-node badge
    propagation.
  - `apps/web/src/components/roadmap/RoadmapWorkspace.tsx`, `TopicRow.tsx` —
    at-risk topic badge propagation.
- **Tests**
  - Backend: `apps/api/tests/test_fsrs_scheduler.py` (21),
    `test_review_model.py` (4, model/schema/cascade/replacement),
    `test_review_endpoints.py` (3, lifecycle/time travel/RBAC/decay),
    `test_review_migration.py` (3, migration round-trip + single linear head).
  - Web: `src/lib/__tests__/review-api.test.ts`,
    `src/lib/__tests__/review-urls.test.ts`,
    `src/hooks/__tests__/useReviewSummary.test.tsx`,
    `src/components/reviews/__tests__/review-workspace.test.tsx`,
    `decay-nudge.test.tsx`, `review-badges.test.tsx`,
    `graph-canvas-review-badge.test.tsx`.
  - Existing lint hygiene: `apps/api/tests/test_branch_integrity.py` and
    `test_standalone_chat.py` had 3 pre-existing ruff import issues fixed so the
    repo-wide lint command passes. `chat-container.test.tsx` now excludes the
    two new review fetches from its persistence-call count assertion.
  - Merge maintenance: `apps/api/tests/test_teach_back_migration.py` now checks
    that Alembic has a single linear head instead of requiring head id
    `20261215_0010`, because this branch chains `20261215_0011` after it.

No shared status files (`docs/ROADMAP.md`, `docs/PRD.md`,
`docs/integration/HANDOFF.md`, `docs/integration/LEARNING_STUDIO_BACKLOG.md`)
were edited. No live provider/search calls or secrets were used; all tests use
deterministic fixtures/mocks.

## Commands and results

Backend focused tests after merging `origin/stage` (isolated
`graphmind_bd107_test`; the shared `graphmind_codex_roadmap_test` was
concurrently reset by other agents during verification):

```bash
ENVIRONMENT=test DATABASE_URL="postgresql+asyncpg://balveerd@localhost:5432/graphmind_bd107_test" \
  /Users/balveerd/Projects/AI/GraphMind/.venv/bin/python -m pytest \
  apps/api/tests/test_fsrs_scheduler.py apps/api/tests/test_review_model.py \
  apps/api/tests/test_review_endpoints.py apps/api/tests/test_review_migration.py \
  apps/api/tests/test_flashcard_model.py apps/api/tests/test_flashcard_endpoints.py \
  apps/api/tests/test_flashcard_cascade.py apps/api/tests/test_teach_back.py \
  apps/api/tests/test_teach_back_migration.py -q
# 48 passed, 3 warnings in 86.59s
```

Backend full suite (isolated `graphmind_bd107_test`, run before merging the
already-green `stage` branch; post-merge focused suite above includes the
merged teach-back tests):

```bash
ENVIRONMENT=test DATABASE_URL="postgresql+asyncpg://balveerd@localhost:5432/graphmind_bd107_test" \
  /Users/balveerd/Projects/AI/GraphMind/.venv/bin/python -m pytest apps/api -q
# 681 passed, 9 warnings in 569.02s
```

Static checks:

```bash
/Users/balveerd/Projects/AI/GraphMind/.venv/bin/python -m ruff check apps/api/src apps/api/tests
# All checks passed!

pnpm --filter @graphmind/web typecheck
# tsc --noEmit passed

pnpm --filter @graphmind/web lint
# Passed with existing repository warnings only (no errors; unused import removed from new test)

git diff --check
# passed
```

Frontend tests and production build:

```bash
pnpm --filter @graphmind/web exec vitest run
# Test Files 139 passed (139); Tests 762 passed (762)

pnpm build
# Next.js production build passed; route /w/[workspaceId]/review generated
```

Alembic/migration:

```bash
PYTHONPATH=apps/api/src:packages/ai-core/src \
  /Users/balveerd/Projects/AI/GraphMind/.venv/bin/python -m alembic heads
# 20261215_0011 (head)

ENVIRONMENT=test DATABASE_URL="postgresql+asyncpg://balveerd@localhost:5432/graphmind_migration_test" \
  PYTHONPATH=apps/api/src:packages/ai-core/src \
  /Users/balveerd/Projects/AI/GraphMind/.venv/bin/python -m alembic downgrade 20261215_0010
# Running downgrade 20261215_0011 -> 20261215_0010

ENVIRONMENT=test DATABASE_URL="postgresql+asyncpg://balveerd@localhost:5432/graphmind_migration_test" \
  PYTHONPATH=apps/api/src:packages/ai-core/src \
  /Users/balveerd/Projects/AI/GraphMind/.venv/bin/python -m alembic upgrade head
# Running upgrade 20261215_0010 -> 20261215_0011; heads remains single 20261215_0011
```

Automated tests use mocked providers/time and mocked web APIs; no live browser
journey was run in this environment. Manual reviewer checks listed in the plan
(open `/w/{workspaceId}/review`, grade and reload persisted state, inspect
canvas/roadmap badges and nudge dismissal, light/dark and keyboard-only
operation) remain for the reviewer.

## Limitations / notes

- Persisted `retrievability` records the recall probability observed at the
  latest review; live decay retrievability is always computed from persisted
  `stability` + `last_review_at` at request time.
- New cards (no state row) are immediately due and are never reported as decay
  alerts; alerts derive only from persisted reviewed state.
- Same-day successful reviews (<1 day) use the FSRS-5 short-term formula
  (weights w17/w18); failures always use the post-lapse formula. Desired
  retention is fixed at 0.90 and scheduling is unfuzzed for deterministic tests.
- `Again` intervals are capped at one day and minimum intervals are 10 minutes
  so graded cards leave the current queue while returning promptly.
- Queue “today”/overdue boundaries are UTC days; scheduled cards due later
  today are included in today's queue and ordered after overdue cards.
- Decay alert `topicIds` come from existing `curriculum_topic_origins` rows
  matching the alert source node (or its chat root); no new roadmap links are
  created.
- The migration follows the repository's additive idempotent pattern (skips
  objects when their tables already exist); partially initialized tables are
  not auto-repaired.
