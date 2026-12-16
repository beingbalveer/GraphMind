# FSRS Spaced Repetition, Review Queue & Decay Alerts — 2026-12-15

Branch: `agent/coder/bd-107` (targets `stage`). Issue: BD-107.

`origin/stage` advanced repeatedly during implementation and review (BD-109
teach-back, BD-114 code challenges, BD-116 study planner/digest, BD-112 smart
discovery, BD-113 active learning modes, BD-110 mastery heatmap/learning stats,
BD-129 pool/replicas, BD-119 canvas view state, BD-125 UX/navigation, BD-128
offline PWA, BD-117 onboarding/career templates, BD-118 prerequisite gates,
BD-120 import/export, BD-121 social learning, BD-123 debate/weekly report,
BD-124 mobile review, BD-127 audit/CMEK, BD-115 node annotations, and related
stage merges). The latest `origin/stage` (`d669552`, with single Alembic head
`20261216_0008_bd115_annotations`) was fetched and merged into this branch; all
13 conflicting files were resolved keeping both features:
`apps/api/src/main.py` (sorted `quiz`, `reexplain`, `reviews` imports and both
router registrations), `apps/api/src/models/__init__.py` (keep
`FlashcardReviewStateModel`/`FlashcardReviewModel` plus stage's
`NodeAnnotationModel`/`QuizSessionModel`), the five migration head-pin tests
(`test_challenge_migration.py`, `test_study_planner_migration.py`,
`test_teach_back_migration.py`, `test_social_learning_migration.py`,
`test_debate_weekly_report_migration.py`), and the web canvas/roadmap
components (`CanvasCard.tsx`, `GraphCanvas.tsx`, `ThreadGraphNode.tsx`,
`ChatContainer.tsx`, `RoadmapWorkspace.tsx`, `TopicRow.tsx`) which keep both
the annotations/quiz/daily-plan/lock features and the FSRS review badges.

The additive review migration was renamed to a unique revision
`20261216_0009_bd107_reviews.py` and re-chained after the current `stage` head
`20261216_0008_bd115_annotations`
(`down_revision = "20261216_0008_bd115_annotations"`). The revision id
`20261216_0009_bd107_review_schedules` suggested in the handoff is 36 chars and
overflows `alembic_version.version_num` (`VARCHAR(32)`), so the 27-char unique
id `20261216_0009_bd107_reviews` is used. Pinned head assertions in
`test_review_migration.py`, `test_challenge_migration.py`,
`test_study_planner_migration.py`, `test_teach_back_migration.py`,
`test_social_learning_migration.py`, `test_debate_weekly_report_migration.py`,
`test_auto_curriculum_migration.py`, `test_audit_cmek_migration.py`, and
`test_enterprise_rbac_sso_migration.py` were updated to
`20261216_0009_bd107_reviews`.

## What changed

- **Persisted additive review state**
  - `apps/api/src/models/flashcard.py` — added `FlashcardReviewStateModel`
    (`flashcard_review_states`, one row per reviewed card with difficulty,
    stability, retrievability snapshot, due/last-review timestamps, reps,
    lapses, state, elapsed/scheduled days) and `FlashcardReviewModel`
    (`flashcard_reviews`, append-only rating history). Both cascade from
    `flashcards` and `workspaces`; existing `flashcards` columns are untouched.
  - `apps/api/src/models/__init__.py` — registers the new models.
  - `apps/api/alembic/versions/20261216_0009_bd107_reviews.py` —
    idempotent additive migration re-chained after the merged `stage` migration
    `20261216_0008_bd115_annotations.py`
    (`down_revision = "20261216_0008_bd115_annotations"`), indexes, check
    constraint on rating 1–4, and reversible downgrade.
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
    propagation alongside stage's annotation indicators and quiz/annotation
    rendering.
  - `apps/web/src/components/roadmap/RoadmapWorkspace.tsx`, `TopicRow.tsx` —
    at-risk topic badge propagation alongside stage's daily-plan deadline locks.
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
  - Merge maintenance: pinned head assertions in all nine migration test files
    listed above now expect the single linear head
    `20261216_0009_bd107_reviews`. The branch's
    `graph-canvas-review-badge.test.tsx` mocks `next/navigation` and
    `@/lib/weeklyReportApi` because merged stage's `WeeklyKnowledgeReportCard`
    is rendered by `GraphCanvas`.

No shared status files (`docs/ROADMAP.md`, `docs/PRD.md`,
`docs/integration/HANDOFF.md`, `docs/integration/LEARNING_STUDIO_BACKLOG.md`)
were edited. No live provider/search calls or secrets were used; all tests use
deterministic fixtures/mocks.

## Commands and results

Final serial-wave merge round: merged current `origin/stage` (`d669552`,
single head `20261216_0008_bd115_annotations`) into `agent/coder/bd-107`,
resolved all 13 conflicting files keeping both features, renamed/re-chained
the review migration to `20261216_0009_bd107_reviews.py` (down
`20261216_0008_bd115_annotations`), and updated every pinned head assertion.
Results below are from the merged branch on 2026-12-16.

Backend focused tests (isolated `graphmind_bd107_review7_test`):

```bash
ENVIRONMENT=test DATABASE_URL="postgresql+asyncpg://balveerd@localhost:5432/graphmind_bd107_review7_test" \
  /Users/balveerd/Projects/AI/GraphMind/.venv/bin/python -m pytest \
  apps/api/tests/test_fsrs_scheduler.py apps/api/tests/test_review_model.py \
  apps/api/tests/test_review_endpoints.py apps/api/tests/test_review_migration.py \
  apps/api/tests/test_flashcard_model.py apps/api/tests/test_flashcard_endpoints.py \
  apps/api/tests/test_flashcard_cascade.py apps/api/tests/test_challenge_migration.py \
  apps/api/tests/test_study_planner_migration.py apps/api/tests/test_teach_back_migration.py \
  apps/api/tests/test_social_learning_migration.py apps/api/tests/test_debate_weekly_report_migration.py \
  apps/api/tests/test_auto_curriculum_migration.py apps/api/tests/test_audit_cmek_migration.py \
  apps/api/tests/test_enterprise_rbac_sso_migration.py apps/api/tests/test_annotation_migration.py \
  apps/api/tests/test_quiz_migration.py -q
# 62 passed, 9 warnings in 9.85s
```

Backend full suite (isolated `graphmind_bd107_review7_test`):

```bash
ENVIRONMENT=test DATABASE_URL="postgresql+asyncpg://balveerd@localhost:5432/graphmind_bd107_review7_test" \
  /Users/balveerd/Projects/AI/GraphMind/.venv/bin/python -m pytest apps/api -q
# 960 passed, 28 warnings in 206.76s
```

Static checks:

```bash
/Users/balveerd/Projects/AI/GraphMind/.venv/bin/python -m ruff check apps/api/src apps/api/tests
# All checks passed!

pnpm --filter @graphmind/web typecheck
# tsc --noEmit passed

pnpm --filter @graphmind/web lint
# exited 0 with existing repository warnings only (no errors)

git diff --check
# passed
```

Frontend tests and production build:

```bash
pnpm --filter @graphmind/web test
# Test Files 195 passed (195); Tests 1080 passed (1080)

pnpm build
# Next.js production build passed; routes /w/[workspaceId]/review,
# /w/[workspaceId]/stats, and /w/[workspaceId]/planner generated
```

Alembic/migration:

```bash
ENVIRONMENT=test DATABASE_URL="postgresql+asyncpg://balveerd@localhost:5432/graphmind_bd107_review7_mig" \
  /Users/balveerd/Projects/AI/GraphMind/.venv/bin/python -m alembic heads
# 20261216_0009_bd107_reviews (head) — single linear head

# isolated copy of graphmind_migration_test (was at 20261215_0011)
ENVIRONMENT=test DATABASE_URL="postgresql+asyncpg://balveerd@localhost:5432/graphmind_bd107_review7_mig" \
  /Users/balveerd/Projects/AI/GraphMind/.venv/bin/python -m alembic upgrade head
# Ran 20261215_0011 -> … -> 20261215_0019_bd123 -> 20261215_0020_onboarding ->
# 20261216_0004_bd108_quiz -> 20261216_0005_bd122_curriculum ->
# 20261216_0006_bd126_rbac -> 20261215_0021 -> 20261216_0007_bd127_audit_cmek ->
# 20261216_0008_bd115_annotations -> 20261216_0009_bd107_reviews (head)

ENVIRONMENT=test DATABASE_URL="postgresql+asyncpg://balveerd@localhost:5432/graphmind_bd107_review7_mig" \
  /Users/balveerd/Projects/AI/GraphMind/.venv/bin/python -m alembic downgrade 20261216_0008_bd115_annotations
# Running downgrade 20261216_0009_bd107_reviews -> 20261216_0008_bd115_annotations
# alembic current: 20261216_0008_bd115_annotations

ENVIRONMENT=test DATABASE_URL="postgresql+asyncpg://balveerd@localhost:5432/graphmind_bd107_review7_mig" \
  /Users/balveerd/Projects/AI/GraphMind/.venv/bin/python -m alembic upgrade head
# Running upgrade 20261216_0008_bd115_annotations -> 20261216_0009_bd107_reviews
# alembic current: 20261216_0009_bd107_reviews (head)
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
- The review migration revision id is `20261216_0009_bd107_reviews` (27 chars)
  rather than the 36-char handoff example because `alembic_version.version_num`
  is `VARCHAR(32)`.
