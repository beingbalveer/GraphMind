# Feature Evidence: In-Canvas Quick Quiz Mode (BD-108)

- **Date:** 2026-12-15
- **Branch:** `agent/coder/bd-108` (based on `origin/stage` at `24d4801508fde8f241a1e262b6ea0b52b8b1f885`, task baseline commit `b6bc378776de569002122ce7733c13c194bd0818`)
- **Feature:** FEATURE_RESEARCH §2.3 — In-Canvas Quick Quiz Mode

## Summary of implementation

- Added persisted `quiz_sessions` model + additive Alembic migration `20261215_0010_add_quiz_sessions.py` chained after `20261016_0009` (single linear head).
- Added quick-quiz schemas, service, and workspace-authorized endpoints:
  - `POST /api/v1/workspaces/{workspace_id}/quiz/generate`
  - `GET /api/v1/workspaces/{workspace_id}/quiz/{quiz_id}`
  - `POST /api/v1/workspaces/{workspace_id}/quiz/{quiz_id}/submit`
- Quick-quiz generation is grounded in the selected assistant node plus parent/sibling context for interleaving. When the provider abstraction resolves to `MockProvider` (no live key/offline), a deterministic grounded generator produces 3–5 mixed-format questions without network calls. Live providers use the existing `ai_core.get_provider` pattern with defensive JSON parsing.
- All four formats are supported end-to-end: `multiple_choice`, `true_false`, `fill_in_blank`, and `open_ended`. Open-ended answers are graded through the provider abstraction with a deterministic heuristic fallback when no live provider is available or grading fails.
- Answer keys/explanations remain server-side until submission. Submission is idempotent on already-completed attempts (no double-counted mastery), updates per-question concepts through `MasteryService.create_or_get_concept` + `update_concept(quiz_result=...)`, and leaves failed generations without a completed attempt.
- Extended the existing `quiz` fenced card renderer (`QuizCard.tsx`) for true/false, fill-in-the-blank input, open-ended textarea with grading feedback/model answer, explanations, and retry states while keeping legacy multiple-choice behavior/tests intact.
- Added accessible `QuickQuizSurface` (shared Drawer/inline, loading/error/empty/retry, progressbar, keyboard focus flow, semantic tokens, dark mode, resume via stored quiz id, `concept-mastery-updated` event) and wired “Quiz me on this” into assistant messages via `LearningActions`/action row and `SidePeekBranchSheet`/canvas side-peek.
- Extended `apps/api/skills/quiz_master/SKILL.md` with the structured quick-quiz contract while preserving legacy fenced quiz cards.
- Did not edit `docs/ROADMAP.md`, `docs/PRD.md`, `docs/integration/HANDOFF.md`, or `docs/integration/LEARNING_STUDIO_BACKLOG.md`.

## Changed files

- `apps/api/src/models/quiz.py` (new)
- `apps/api/src/models/__init__.py`
- `apps/api/src/schemas/quiz.py` (new)
- `apps/api/src/services/quiz_service.py` (new)
- `apps/api/src/routers/quiz.py` (new)
- `apps/api/src/main.py`
- `apps/api/alembic/versions/20261215_0010_add_quiz_sessions.py` (new)
- `apps/api/skills/quiz_master/SKILL.md`
- `apps/api/tests/test_quiz_service.py` (new)
- `apps/api/tests/test_quiz_endpoints.py` (new)
- `apps/api/tests/test_quiz_migration.py` (new)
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

Environment: isolated test database `graphmind_codex_roadmap_test`; repo Python 3.12 virtualenv used for pytest/ruff; web dependencies resolved via the repository's local `node_modules`.

### Backend

```bash
ENVIRONMENT=test DATABASE_URL="postgresql+asyncpg://balveerd@localhost:5432/graphmind_codex_roadmap_test" \
  /Users/balveerd/Projects/AI/GraphMind/.venv/bin/python -m pytest \
  apps/api/tests/test_quiz_endpoints.py apps/api/tests/test_quiz_service.py \
  apps/api/tests/test_mastery_service.py apps/api/tests/test_flashcard_endpoints.py -q
```

Result: `17 passed, 3 warnings` (Starlette HTTP_422 deprecation warnings only).

```bash
ENVIRONMENT=test DATABASE_URL="postgresql+asyncpg://balveerd@localhost:5432/graphmind_codex_roadmap_test" \
  /Users/balveerd/Projects/AI/GraphMind/.venv/bin/python -m pytest \
  apps/api/tests/test_quiz_service.py apps/api/tests/test_quiz_endpoints.py \
  apps/api/tests/test_quiz_migration.py apps/api/tests/test_mastery_service.py \
  apps/api/tests/test_flashcard_endpoints.py apps/api/tests/test_flashcard_cascade.py -q
```

Result: `22 passed, 7 warnings`.

```bash
/Users/balveerd/Projects/AI/GraphMind/.venv/bin/ruff check apps/api/src \
  apps/api/tests/test_quiz_service.py apps/api/tests/test_quiz_endpoints.py \
  apps/api/tests/test_quiz_migration.py
```

Result: `All checks passed!`.

`python -m alembic heads` result: `20261215_0010 (head)` — single linear head; migration round-trip/idempotency verified by `test_quiz_migration.py`.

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

Result: `6 passed (6 files), 22 passed (22 tests)`.

Full web suite:

```bash
pnpm --filter @graphmind/web exec vitest run
```

Result: `133 passed (134 files), 734 passed (735 tests)`; the only failure was `src/context/__tests__/PreferencesContext.test.tsx` (unrelated to this change). Re-running that file alone passed: `3 passed (3 tests)`.

## Coverage added

- Deterministic mixed-format generation from `MockProvider` path with no network/API keys; selected node + parent/sibling context interleaving.
- Defensive provider JSON parsing (all four formats, rejects malformed/short output) and recoverable provider failure without persisting a completed attempt.
- Endpoint lifecycle: generate → resume GET → submit → mastery update (`timesQuizzed`, `timesCorrect`, `confidenceScore`, `masteryLevel`, node link) → idempotent duplicate submit (no double counting) → workspace authorization isolation (foreign workspace/node/quiz return 404, user/short/empty/streaming nodes return 422) → submit validation error remains in progress.
- Mixed correct/incorrect scoring and open-ended grading fallback when provider grading fails.
- Frontend: all four formats in `QuickQuizSurface`/`QuizCard`, progress, keyboard activation/focus, error/retry for generate and submit, empty state, resume from storage, Drawer rendering, mastery event dispatch, and “Quiz me on this” in assistant learning actions, message action row, and canvas side-peek.

## Limitations / follow-ups

- Live-provider generation/grading was exercised only through deterministic mocked providers; no live provider/network calls were made by design.
- Full `ruff check apps/api/tests` still reports pre-existing issues in untouched files `test_branch_integrity.py` and `test_standalone_chat.py`; changed-file lint is clean.
- Full web vitest run showed one unrelated flaky failure in `PreferencesContext.test.tsx` (passes in isolation).
- `quiz_sessions` has workspace/node cascade FKs; explicit cascade regression coverage was exercised implicitly via foreign-key constraints and migration insert/delete, not via a dedicated branch-deletion test.
