# FSRS Spaced Repetition, Review Queue & Decay Alerts — 2026-12-15

Branch: `agent/coder/bd-107` (targets `stage`). Issue: BD-107.

`origin/stage` advanced repeatedly during implementation and review (BD-109
teach-back, BD-114 code challenges, BD-116 study planner/digest, BD-112 smart
discovery, BD-113 active learning modes, BD-110 mastery heatmap/learning stats,
BD-129 pool/replicas, BD-119 canvas view state, BD-125 UX/navigation, BD-128
offline PWA, BD-117 onboarding/career templates, BD-118 prerequisite gates,
BD-120 import/export, BD-121 social learning, BD-123 debate/weekly report,
BD-124 mobile review, and related stage merges). The latest `origin/stage`
(`a7f7a32`, with single Alembic head `20261215_0020_onboarding`) was fetched
and merged into this branch; all 13 conflicting files were resolved keeping
both features (router/model registrations, layout and container view modes,
sidebar navigation/active guards, canvas card locks + review badges, roadmap
gate + review badges, URL helpers, and migration head pins). The additive
review migration was renamed to unique revision
`20261215_0021_add_flashcard_review_schedules.py` and re-chained after the
current `stage` head `20261215_0020_onboarding`
(`down_revision = "20261215_0020_onboarding"`), with pinned head assertions in
the review, challenge, study-planner, teach-back, social-learning, and
debate/weekly-report migration tests updated to `20261215_0021`.

## What changed

- **Persisted additive review state**
  - `apps/api/src/models/flashcard.py` — added `FlashcardReviewStateModel`
    (`flashcard_review_states`, one row per reviewed card with difficulty,
    stability, retrievability snapshot, due/last-review timestamps, reps,
    lapses, state, elapsed/scheduled days) and `FlashcardReviewModel`
    (`flashcard_reviews`, append-only rating history). Both cascade from
    `flashcards` and `workspaces`; existing `flashcards` columns are untouched.
  - `apps/api/src/models/__init__.py` — registers the new models.
  - `apps/api/alembic/versions/20261215_0021_add_flashcard_review_schedules.py` —
    idempotent additive migration re-chained after the merged `stage` migration
    `20261215_0020_onboarding_career_templates.py`
    (`down_revision = "20261215_0020_onboarding"`), indexes, check constraint
    on rating 1–4, and reversible downgrade.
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
  - Merge maintenance: pinned head assertions in
    `test_teach_back_migration.py`, `test_challenge_migration.py`,
    `test_study_planner_migration.py`, `test_social_learning_migration.py`,
    `test_debate_weekly_report_migration.py`, and `test_review_migration.py`
    now expect the single linear head `20261215_0021`. Conflict resolutions in
    `CanvasCard.tsx`, `GraphCanvas.tsx`, `ThreadGraphNode.tsx`,
    `ChatContainer.tsx`, `ChatSidebar.tsx`, `MainHeader.tsx`, `Navbar.tsx`,
    `layout.tsx`, `TopicRow.tsx`, `urls.ts`, `main.py`, and `models/__init__.py`
    preserve both review features and stage features (locks, learning stats,
    mobile review, debate, publications, onboarding, etc.). The branch's
    `graph-canvas-review-badge.test.tsx` mocks `next/navigation` and
    `@/lib/weeklyReportApi` because merged stage's `WeeklyKnowledgeReportCard`
    is now rendered by `GraphCanvas`.

No shared status files (`docs/ROADMAP.md`, `docs/PRD.md`,
`docs/integration/HANDOFF.md`, `docs/integration/LEARNING_STUDIO_BACKLOG.md`)
were edited. No live provider/search calls or secrets were used; all tests use
deterministic fixtures/mocks.

## Commands and results

Final merge round: merged current `origin/stage` (`a7f7a32`, including
BD-128 offline PWA, BD-117 onboarding templates, BD-118 prerequisite gates,
BD-120 import/export, BD-121 social learning, BD-123 debate/weekly report,
BD-124 mobile review, BD-125 navigation, BD-110 learning stats, and related
stage merges), resolved all 13 conflicting files keeping both features,
renamed the review migration to `20261215_0021` (down
`20261215_0020_onboarding`), updated all six pinned head assertions, and
added the missing router/weekly-report mocks to the branch's GraphCanvas
review-badge test. Results below are from the merged branch on 2026-12-16.

Backend focused tests (isolated `graphmind_bd107_review6_test`):

```bash
ENVIRONMENT=test DATABASE_URL="postgresql+asyncpg://balveerd@localhost:5432/graphmind_bd107_review6_test" \
  /Users/balveerd/Projects/AI/GraphMind/.venv/bin/python -m pytest \
  apps/api/tests/test_fsrs_scheduler.py apps/api/tests/test_review_model.py \
  apps/api/tests/test_review_endpoints.py apps/api/tests/test_review_migration.py \
  apps/api/tests/test_flashcard_model.py apps/api/tests/test_flashcard_endpoints.py \
  apps/api/tests/test_flashcard_cascade.py apps/api/tests/test_challenge_migration.py \
  apps/api/tests/test_study_planner_migration.py apps/api/tests/test_teach_back_migration.py \
  apps/api/tests/test_social_learning_migration.py apps/api/tests/test_debate_weekly_report_migration.py -q
# 51 passed, 5 warnings in 32.90s
```

Backend full suite (isolated `graphmind_bd107_review6_test`):

```bash
ENVIRONMENT=test DATABASE_URL="postgresql+asyncpg://balveerd@localhost:5432/graphmind_bd107_review6_test" \
  /Users/balveerd/Projects/AI/GraphMind/.venv/bin/python -m pytest apps/api -q
# 857 passed, 19 warnings in 673.66s (11:13)
```

Static checks:

```bash
/Users/balveerd/Projects/AI/GraphMind/.venv/bin/python -m ruff check apps/api/src apps/api/tests
# All checks passed!

pnpm --filter @graphmind/web typecheck
# tsc --noEmit passed

pnpm --filter @graphmind/web lint
# Passed with existing repository warnings only (no errors)

git diff --check
# passed
```

Frontend tests and production build:

```bash
pnpm --filter @graphmind/web test
# Test Files 182 passed (182); Tests 1002 passed (1002)

pnpm build
# Next.js production build passed; routes /w/[workspaceId]/review,
# /w/[workspaceId]/stats, and /w/[workspaceId]/planner generated
```

Alembic/migration:

```bash
ENVIRONMENT=test DATABASE_URL="postgresql+asyncpg://balveerd@localhost:5432/graphmind_bd107_review6_mig" \
  /Users/balveerd/Projects/AI/GraphMind/.venv/bin/python -m alembic heads
# 20261215_0021 (head) — single linear head

# isolated copy of graphmind_migration_test (was at 20261215_0011)
ENVIRONMENT=test DATABASE_URL="postgresql+asyncpg://balveerd@localhost:5432/graphmind_bd107_review6_mig" \
  /Users/balveerd/Projects/AI/GraphMind/.venv/bin/python -m alembic upgrade head
# Ran 20261215_0011 -> 0012 -> 0013 -> 0014 -> 0015 -> 0016 -> 0017 ->
# 0018 -> 0019_bd123 -> 0020_onboarding -> 0021
# alembic current: 20261215_0021 (head)

ENVIRONMENT=test DATABASE_URL="postgresql+asyncpg://balveerd@localhost:5432/graphmind_bd107_review6_mig" \
  /Users/balveerd/Projects/AI/GraphMind/.venv/bin/python -m alembic downgrade 20261215_0020_onboarding
# Running downgrade 20261215_0021 -> 20261215_0020_onboarding
# alembic current: 20261215_0020_onboarding

ENVIRONMENT=test DATABASE_URL="postgresql+asyncpg://balveerd@localhost:5432/graphmind_bd107_review6_mig" \
  /Users/balveerd/Projects/AI/GraphMind/.venv/bin/python -m alembic upgrade head
# Running upgrade 20261215_0020_onboarding -> 20261215_0021
# alembic current: 20261215_0021 (head)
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
