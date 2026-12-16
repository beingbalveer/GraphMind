# Feature Evidence: In-Canvas Quick Quiz Mode (BD-108)

- **Date:** 2026-12-15 (review fixes + stage merge 2026-12-16)
- **Branch:** `agent/coder/bd-108` (merge of `origin/stage` at `a7f7a324b3176aab7025c0c5e14ffd82c26fa396` into the branch; prior base `372eef25520efaeba77f6d6872669161bc11234c`; original task baseline `b6bc378776de569002122ce7733c13c194bd0818`)
- **Feature:** FEATURE_RESEARCH §2.3 — In-Canvas Quick Quiz Mode

## Summary of implementation

- Added persisted `quiz_sessions` model + additive Alembic migration `20261216_0004_bd108_quiz.py` (`revision = "20261216_0004_bd108_quiz"`, `down_revision = "20261215_0020_onboarding"`), re-chained after the current stage head for a single linear head.
- Merged current `origin/stage` (`a7f7a32`) and resolved the three content conflicts preserving both sides: `apps/api/src/main.py` keeps the `quiz` router plus stage's `publications`, `debate`, and `flashcards.workspace_router` routers; `apps/api/src/models/__init__.py` keeps `QuizSessionModel` plus `UserOnboardingProfile`; `apps/web/src/components/chat/QuizCard.tsx` keeps the multi-format `SingleQuizCard` implementation and preserves BD-111's `recordLearningActivity` `quiz_completed` event (subject `(item.concept?.trim() || item.question.trim()).slice(0, 128)`) in `handleSelect`.
- Added quick-quiz schemas, service, and workspace-authorized endpoints:
  - `POST /api/v1/workspaces/{workspace_id}/quiz/generate`
  - `GET /api/v1/workspaces/{workspace_id}/quiz/{quiz_id}`
  - `POST /api/v1/workspaces/{workspace_id}/quiz/{quiz_id}/submit`
- Quick-quiz generation is grounded in the selected assistant node plus parent/sibling context for interleaving. When the provider abstraction resolves to `MockProvider` (no live key/offline), a deterministic grounded generator produces 3–5 mixed-format questions without network calls. Live providers use the existing `ai_core.get_provider` pattern with defensive JSON parsing.
- All four formats are supported end-to-end: `multiple_choice`, `true_false`, `fill_in_blank`, and `open_ended`. Open-ended answers are graded through the provider abstraction with a deterministic heuristic fallback when no live provider is available or grading fails.
- Answer keys/explanations remain server-side until submission. Submission locks the `quiz_sessions` row with `SELECT ... FOR UPDATE` before grading so concurrent/duplicate submits serialize: the losing request returns the persisted result without re-applying mastery, updates per-question concepts through `MasteryService.create_or_get_concept` + `update_concept(quiz_result=...)`, and leaves failed generations without a completed attempt.
- Review defects fixed after the first review: (1) `QuickQuizSurface` keeps the quiz UI mounted while submitting, disables controls, and renders a `role="status"` “Grading your answers…” indicator (covered by a pending-submit test); (2) duplicate/concurrent submit is row-locked and idempotent (covered by a concurrency test asserting one set of mastery increments). Non-blocking nits also addressed: open-ended `QuizCard` feedback is labeled “Feedback” (no false “AI-graded” claim), and multiple-choice result feedback maps option IDs to option text.
- Extended the existing `quiz` fenced card renderer (`QuizCard.tsx`) for true/false, fill-in-the-blank input, open-ended textarea with grading feedback/model answer, explanations, and retry states while keeping legacy multiple-choice behavior/tests intact.
- Added accessible `QuickQuizSurface` (shared Drawer/inline, loading/error/empty/retry, progressbar, keyboard focus flow, semantic tokens, dark mode, resume via stored quiz id, `concept-mastery-updated` event) and wired “Quiz me on this” into assistant messages via `LearningActions`/action row and `SidePeekBranchSheet`/canvas side-peek.
- Extended `apps/api/skills/quiz_master/SKILL.md` with the structured quick-quiz contract while preserving legacy fenced quiz cards.
- Merge/review-round-2 fixes: merged current `origin/stage` (`a7f7a32`) resolving the three conflicts without dropping stage features or BD-111 learning activity recording, renamed/re-chained the quiz migration to `20261216_0004_bd108_quiz` after `20261215_0020_onboarding`, and updated every migration head assertion/evidence reference.
- Did not edit `docs/ROADMAP.md`, `docs/PRD.md`, `docs/integration/HANDOFF.md`, or `docs/integration/LEARNING_STUDIO_BACKLOG.md`.

## Changed files

- `apps/api/src/models/quiz.py` (new)
- `apps/api/src/models/__init__.py`
- `apps/api/src/schemas/quiz.py` (new)
- `apps/api/src/services/quiz_service.py` (new)
- `apps/api/src/routers/quiz.py` (new)
- `apps/api/src/main.py`
- `apps/api/alembic/versions/20261216_0004_bd108_quiz.py` (new; re-chained after `20261215_0020_onboarding`)
- `apps/api/skills/quiz_master/SKILL.md`
- `apps/api/tests/test_quiz_service.py` (new)
- `apps/api/tests/test_quiz_endpoints.py` (new)
- `apps/api/tests/test_quiz_migration.py` (new; re-chained head/path assertions)
- `apps/api/tests/test_challenge_migration.py`
- `apps/api/tests/test_debate_weekly_report_migration.py`
- `apps/api/tests/test_social_learning_migration.py`
- `apps/api/tests/test_study_planner_migration.py`
- `apps/api/tests/test_teach_back_migration.py`
- `apps/web/src/lib/quizApi.ts` (new)
- `apps/web/src/components/chat/QuizCard.tsx`
- `apps/web/src/components/quiz/QuickQuizSurface.tsx` (new)
- `apps/web/src/components/chat/LearningActions.tsx`
- `apps/web/src/components/chat/ChatMessage.tsx`
- `apps/web/src/components/chat/SidePeekBranchSheet.tsx`
- `apps/web/src/components/chat/ChatContainer.tsx`
- `apps/web/src/components/chat/__tests__/quiz-card-formats.test.tsx` (new)
- `apps/web/src/components/quiz/__tests__/quick-quiz.test.tsx` (new)
- `apps/web/src/components/quiz/__tests__/quick-quiz-integration.test.tsx` (new)
- `docs/quality/feature-quiz-mode-2026-12-15.md` (new)

## Commands and results

Environment: isolated test database `graphmind_bd108_merge_test` on the merged `origin/stage` (`a7f7a32`) tree; repo Python 3.12 virtualenv used for pytest/ruff; web dependencies resolved via pnpm offline install from the workspace store.

### Backend

```bash
ENVIRONMENT=test DATABASE_URL="postgresql+asyncpg://balveerd@localhost:5432/graphmind_bd108_merge_test" \
  /Users/balveerd/Projects/AI/GraphMind/.venv/bin/python -m pytest \
  apps/api/tests/test_quiz_service.py apps/api/tests/test_quiz_endpoints.py \
  apps/api/tests/test_quiz_migration.py apps/api/tests/test_challenge_migration.py \
  apps/api/tests/test_debate_weekly_report_migration.py \
  apps/api/tests/test_social_learning_migration.py \
  apps/api/tests/test_study_planner_migration.py apps/api/tests/test_teach_back_migration.py \
  apps/api/tests/test_canvas_view_state_migration.py apps/api/tests/test_mastery_service.py -q
```

Result: `28 passed, 9 warnings` (Starlette HTTP_422 and SQLAlchemy Inspector deprecation warnings only).

```bash
ENVIRONMENT=test DATABASE_URL="postgresql+asyncpg://balveerd@localhost:5432/graphmind_bd108_merge_test" \
  /Users/balveerd/Projects/AI/GraphMind/.venv/bin/python -m pytest apps/api/tests -q
```

Result: `841 passed, 24 warnings` on the merged tree.

```bash
/Users/balveerd/Projects/AI/GraphMind/.venv/bin/ruff check apps/api/src \
  apps/api/tests/test_quiz_service.py apps/api/tests/test_quiz_endpoints.py \
  apps/api/tests/test_quiz_migration.py apps/api/tests/test_challenge_migration.py \
  apps/api/tests/test_debate_weekly_report_migration.py apps/api/tests/test_social_learning_migration.py \
  apps/api/tests/test_study_planner_migration.py apps/api/tests/test_teach_back_migration.py
```

Result: `All checks passed!`.

`python -m alembic heads` result: `20261216_0004_bd108_quiz (head)` — single linear head after `20261215_0020_onboarding`; migration round-trip/idempotency verified by `test_quiz_migration.py` and the stage migration-head assertions were updated to the new single head.

### Frontend

```bash
pnpm --filter @graphmind/web exec tsc --noEmit
```

Result: exit 0.

```bash
pnpm --filter @graphmind/web exec vitest run \
  src/components/quiz \
  src/components/chat/__tests__/quiz-card-formats.test.tsx \
  src/components/chat/__tests__/learning-actions.test.tsx \
  src/components/chat/__tests__/auxiliary-panels.test.tsx \
  src/components/chat/__tests__/cross-surface-learning.test.tsx
```

Result: `6 passed (6 files), 26 passed (26 tests)`.

Chat component suite:

```bash
pnpm --filter @graphmind/web exec vitest run src/components/chat
```

Result: `19 passed (19 files), 123 passed (123 tests)`.

Full web suite:

```bash
pnpm --filter @graphmind/web exec vitest run
```

Result: `178 passed (178 files), 989 passed (989 tests)` on the merged tree; `next build` succeeded (exit 0).

## Coverage added

- Deterministic mixed-format generation from `MockProvider` path with no network/API keys; selected node + parent/sibling context interleaving.
- Defensive provider JSON parsing (all four formats, rejects malformed/short output) and recoverable provider failure without persisting a completed attempt.
- Endpoint lifecycle: generate → resume GET → submit → mastery update (`timesQuizzed`, `timesCorrect`, `confidenceScore`, `masteryLevel`, node link) → idempotent duplicate submit (no double counting) → workspace authorization isolation (foreign workspace/node/quiz return 404, user/short/empty/streaming nodes return 422) → submit validation error remains in progress.
- Mixed correct/incorrect scoring and open-ended grading fallback when provider grading fails.
- Frontend: all four formats in `QuickQuizSurface`/`QuizCard`, progress, keyboard activation/focus, error/retry for generate and submit, pending-submit loading state and disabled controls, option-id-to-text result display, empty state, resume from storage, Drawer rendering, mastery event dispatch, and “Quiz me on this” in assistant learning actions, message action row, and canvas side-peek.
- Concurrency: overlapping duplicate submits serialize on the locked quiz row and apply exactly one set of mastery increments.

## Limitations / follow-ups

- Live-provider generation/grading was exercised only through deterministic mocked providers; no live provider/network calls were made by design.
- Full `ruff check apps/api/tests` still reports pre-existing issues in untouched files `test_branch_integrity.py` and `test_standalone_chat.py`; changed-file lint is clean.
- `quiz_sessions` has workspace/node cascade FKs; explicit cascade regression coverage was exercised implicitly via foreign-key constraints and migration insert/delete, not via a dedicated branch-deletion test.
