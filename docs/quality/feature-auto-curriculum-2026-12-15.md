# Auto-Curriculum Generator (deadline + daily unlocks) — 2026-12-15

Issue: BD-122 (`[Phase7] Auto-curriculum generator with deadline and daily unlocks`)
Branch: `agent/coder/bd-122` (targets `stage`)
Base: current `origin/stage` (`a2df091`) merged into the task branch at merge commit `85061d7`; every deliverable commit sits on `agent/coder/bd-122`. Review round 1 asked for a refresh against `a2df091` (BD-108 quiz mode, migration `20261216_0004_bd108_quiz`): the five migration head-assertion conflicts were resolved to the new single head and the auto-curriculum migration was re-chained after `20261216_0004_bd108_quiz`. Earlier bases (`372eef2`, `a7f7a32` at `8547577`) were preserved in history.

## What changed

- **Deadline profile contract**
  - `apps/api/src/schemas/curriculum.py` — optional paired `targetDate` / `dailyMinutes` on `RoadmapRequest`, server-recorded `startDate` on `LearningProfile`, and `DailyPlan*` / `DailySchedule*` DTOs.
  - `apps/api/src/services/roadmap/generator_request.py` — deadline pairing, target-date range (UTC today through +365 days) and 15–600 minute / 15-minute-step validation with typed `GeneratorRequestError` codes.
  - `apps/api/src/services/roadmap/workload.py` — server UTC `utc_today`, `has_deadline`, `deadline_days`, `capacity_minutes` (actual days × daily minutes for deadline profiles), deadline pacing in `normalize_profile` (derives `study_weeks` / `weekly_minutes`), `selected_core_topics`.
  - `apps/api/src/services/roadmap/validation.py` — deadline-aware capacity (`CAPACITY_EXCEEDED`) and message; non-deadline behavior unchanged.
  - `apps/api/src/services/roadmap/orchestrator.py` — deadline capacity repair message and keeps deadline pacing instead of cloning clarification duration/hours; existing duration/hours-only roadmaps unchanged.
- **Deterministic daily schedule + persistence + API**
  - `apps/api/src/services/roadmap/daily_plan.py` (new) — pure `build_daily_schedule` splitting prerequisite-first core topics across days of `dailyMinutes`, rejecting empty/cyclic/over-capacity/invalid plans; `create_plan` / `refresh_active_plan`; `DailyPlanService.read` and `catch_up`; `locked_topic_info` with server UTC unlock boundaries.
  - `apps/api/src/models/roadmap.py` + `apps/api/src/models/__init__.py` — `AutoCurriculumPlan` (`auto_curriculum_plans`, `roadmap_id` PK/FK cascade, revision/date/budget/catch-up/schedule JSON, check constraints).
  - `apps/api/alembic/versions/20261216_0005_bd122_curriculum.py` (new) — additive, idempotent migration re-chained after current stage head `20261216_0004_bd108_quiz` with unique revision id `20261216_0005_bd122_curriculum` and `down_revision = "20261216_0004_bd108_quiz"` (renamed from the pre-merge `20261215_0014`, intermediate `20261215_0021`, and earlier reproduced `20261216_0002_bd122_curriculum` names to keep one linear head). Stage's `20261216_0004_bd108_quiz` migration is unchanged.
  - `apps/api/src/services/roadmap/publication.py` — creates the plan during deadline publication; schedule failures become recoverable `PLAN_SCHEDULE_INVALID` job errors so retry succeeds.
  - `apps/api/src/services/roadmap/revision_service.py` — carries deadline fields through refinement requests and refreshes the persisted schedule on active-revision edits/refinements/restores while preserving plan dates/catch-up state.
  - `apps/api/src/routers/curriculum.py` — `GET /workspaces/{workspaceId}/roadmap/daily-plan` (read) and `POST .../daily-plan/catch-up` (write; `409 PLAN_FULLY_UNLOCKED` at final day); `404 PLAN_NOT_FOUND` when absent.
  - `apps/api/src/services/roadmap/tutor.py` + `apps/api/src/services/roadmap/progress.py` — server-side `409 TOPIC_LOCKED` on lesson start and progress writes for locked topics; `topic_progress` remains the single progress source.
- **Web UI on shared primitives**
  - `apps/web/src/lib/roadmapTypes.ts`, `apps/web/src/lib/roadmapApi.ts` — deadline profile fields, daily-plan types, read/catch-up client calls.
  - `apps/web/src/hooks/useDailyPlan.ts` (new) — keyed fetch/catch-up hook with abort, loading/error/retry and catch-up error state; ignores `PLAN_NOT_FOUND` for non-deadline roadmaps.
  - `apps/web/src/components/workspace/RoadmapModal.tsx` — optional target-date and daily-minutes fields using shared `Input` / `Button` primitives with accessible inline validation; deadline submissions omit legacy duration/hours and non-deadline submissions are unchanged.
  - `apps/web/src/components/roadmap/DailyPlanPanel.tsx` (new) — today's unlocked lessons, overdue/progress badges, catch-up with error handling, read-only disabling, collapsible full day-by-day schedule with locked unlock dates; semantic tokens and dark-mode compliant.
  - `apps/web/src/components/roadmap/RoadmapWorkspace.tsx`, `TopicRow.tsx`, `TopicBriefDrawer.tsx`, `TopicProgressControl.tsx` — locked rows/notice and disabled start/progress for locked topics; merged tree preserves stage's BD-118 prerequisite gates (`gate?.locked`, guidance labels), `TopicRow` gate call sites, `Link`/`buildPublicRoadmapUrl`/`forkedFrom` provenance, and `onOpenTopic` navigation alongside the deadline lock props and daily-plan panel. `apps/web/src/components/chat/ChatContainer.tsx` wires daily plan state and lock info without URL changes.
- **Tests**
  - `apps/api/tests/roadmap/test_auto_curriculum.py` (new) — schedule splitting, empty/cyclic/over-capacity rejection, deadline validation/normalization, deadline capacity validation, publish plan creation, recoverable schedule failure + retry, unlock boundaries before/on/after date, catch-up boundaries/errors, progress persistence and locked rejection, permissions/absent plan, active revision refresh, jobs API rejection, non-deadline `PLAN_NOT_FOUND`.
  - `apps/api/tests/test_auto_curriculum_migration.py` (new) — single linear head at `20261216_0005_bd122_curriculum` after `20261216_0004_bd108_quiz`, idempotent upgrade/downgrade, table/column/constraint checks, defensive partial-table handling.
  - `apps/api/tests/test_teach_back_migration.py`, `test_challenge_migration.py`, `test_study_planner_migration.py`, `test_social_learning_migration.py`, `test_debate_weekly_report_migration.py` — merge conflicts resolved and head assertions updated to the new single head `20261216_0005_bd122_curriculum`; stage's `test_quiz_migration.py` is preserved and passes unchanged.
  - `apps/web/src/components/roadmap/__tests__/daily-plan.test.tsx` (new) — panel rendering, today's lessons/progress, catch-up, disabled states, error/retry, locked lesson start/progress notice.
  - `apps/web/src/components/roadmap/__tests__/generation-flow.test.tsx`, `roadmap-workspace.test.tsx`, `fixtures.ts`, `apps/web/src/lib/__tests__/roadmap-api.test.ts` — deadline form validation/mapping/idempotency, locked rows/unlocked CTA, daily-plan client calls, plus stage's `forkedFrom` provenance test preserved.
- This evidence record.

No shared status files (`docs/ROADMAP.md`, `docs/PRD.md`,
`docs/integration/HANDOFF.md`, `docs/integration/LEARNING_STUDIO_BACKLOG.md`)
were edited. No live provider or network calls were made in tests.

## Commands and results

Backend commands used the repository virtualenv interpreter from the worktree
root with an isolated fresh `graphmind_bd122_verify_test` database:

```bash
/Users/balveerd/Projects/AI/GraphMind/.venv/bin/python -m alembic heads
# 20261216_0005_bd122_curriculum (head) — single linear chain after 20261216_0004_bd108_quiz

ENVIRONMENT=test DATABASE_URL="postgresql+asyncpg://balveerd@localhost:5432/graphmind_bd122_verify_test" \
  /Users/balveerd/Projects/AI/GraphMind/.venv/bin/python -m pytest \
  apps/api/tests/test_auto_curriculum_migration.py \
  apps/api/tests/roadmap/test_auto_curriculum.py \
  apps/api/tests/test_teach_back_migration.py \
  apps/api/tests/test_challenge_migration.py \
  apps/api/tests/test_study_planner_migration.py \
  apps/api/tests/test_social_learning_migration.py \
  apps/api/tests/test_debate_weekly_report_migration.py \
  apps/api/tests/test_quiz_migration.py -q
# 27 passed

ENVIRONMENT=test DATABASE_URL="postgresql+asyncpg://balveerd@localhost:5432/graphmind_bd122_verify_test" \
  /Users/balveerd/Projects/AI/GraphMind/.venv/bin/python -m pytest apps/api/tests -q
# 856 passed

/Users/balveerd/Projects/AI/GraphMind/.venv/bin/ruff check <changed API files>
# All checks passed!
```

Frontend commands from the worktree root after `pnpm install --frozen-lockfile`:

```bash
pnpm --filter @graphmind/web test
# vitest run: 179 files, 1003 tests passed

pnpm --filter @graphmind/web typecheck
# passed (tsc --noEmit)

pnpm build
# @graphmind/shared build + Next.js production build passed
```

## Limitations / out of scope

- No changes to public snapshot publishing/catalog/save-copy flows or the
  `/studio-preview` `StudioGoalForm` harness; saved public copies do not get
  deadline plans.
- No notifications/reminders/calendar sync, manual rescheduling of missed days,
  per-workspace-member plan schedules/catch-up state, FSRS/spaced-repetition
  integration, or live-provider changes.
- No new URL route; the daily plan lives on the existing `/w/{workspaceId}`
  roadmap page and reuses existing guided lesson and chat routes.
- Unlock boundaries use the server UTC date (injectable in tests); the UI
  renders server dates/statuses. Existing non-deadline roadmaps and saved
  public copies keep full pre-existing behavior.
