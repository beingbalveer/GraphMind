# Evidence — Active Learning Modes (BD-113)

- **Date:** 2026-12-15
- **Branch:** `agent/coder/bd-113-a7761e5cc2fb` (starting commit `9a10ef0`, merged current `origin/stage` `c483350`, targets `stage`)
- **Feature:** FEATURE_RESEARCH §5.2 Analogy Builder, §5.3 Socratic Dialogue Mode, §5.4 Concept Comparison Challenge
- **Review follow-up:** Addressed Reviewer blocking findings 1–2 and the AnalogyModal retry note; re-chained support migration after the latest `origin/stage` head (`20261215_0012_add_study_planner_and_digest`) as `20261215_0013`.
- **Merge follow-up:** Merged `origin/stage` (`c483350`, BD-116 study planner/digest) cleanly and re-chained the BD-113 migration to `20261215_0013` (`down_revision = "20261215_0012"`) to restore a single linear Alembic head after the merge blocker.

## What changed

### Backend
- `apps/api/src/models/learning_modes.py` — new `AnalogyModel`, `AnalogyVoteModel`, `ComparisonModel`, `ComparisonAttemptModel` with cascade FKs, per-user/item vote uniqueness, and idempotent client attempt uniqueness.
- `apps/api/src/models/__init__.py` — export new models (plus BD-116 study planner models from merged stage).
- `apps/api/alembic/versions/20261215_0013_add_active_learning_modes.py` — additive migration chained after `20261215_0012`, with table-existence guards and downgrade drops.
- `apps/api/src/schemas/learning_modes.py` — camelCase request/response schemas and strict JSON draft validators with length caps.
- `apps/api/src/services/learning_modes_common.py` — shared provider key/config resolution and robust strict-JSON extraction.
- `apps/api/src/services/analogy_service.py` — provider-backed 2–3 analogy generation (prior resonated/not-resonated framing included in prompt), per-user persistence, vote upsert/clear.
- `apps/api/src/services/comparison_service.py` — provider-backed comparison + fill-in-the-blank generation, deterministic trim/case/punctuation grading, idempotent attempts, attempt history.
- `apps/api/src/services/tutoring_modes.py` — Socratic `/socratic` prefix parsing/stripping and tutor style resolution (explicit request toggle/style → prefix → explicit false → persisted preference).
- `apps/api/src/routers/learning_modes.py` — `/api/v1/workspaces/{workspace_id}/nodes/{node_id}/analogies` (GET, POST `/generate`, PUT/DELETE `/{item_id}/vote`) and `/api/v1/workspaces/{workspace_id}/comparisons` (GET, POST, GET `/{id}`, POST `/{id}/attempts`), all workspace-scoped with read/write role dependencies.
- `apps/api/src/main.py` — register both learning-mode and merged study-planner routers.
- `apps/api/src/routers/chat.py` — `socraticMode`/`tutorStyle` request fields, `/socratic` prefix stripping from model input, Socratic/concise/detailed directive appended after system-prompt bounding in both `/completions` and `/stream`.

### Frontend & shared
- `packages/shared/src/index.ts` — analogy/vote/comparison/attempt TypeScript contracts.
- `apps/web/src/lib/apiClient.ts` — added typed `put` helper.
- `apps/web/src/lib/learningModesApi.ts` — typed API client wrappers.
- `apps/web/src/components/learning/AnalogyModal.tsx` — load/persist analogies, generate/retry/error/empty states (Retry re-runs the failed load or generation action), accessible vote toggles with pressed state and live confirmation.
- `apps/web/src/components/learning/ComparisonModal.tsx` — source prefilled, accessible second-node selector from tree/workspace snapshot, saved comparison auto-load, side-by-side table, fill-in-the-blank submission with per-blank feedback, score live region, persisted attempt reload.
- `apps/web/src/components/chat/ChatMessage.tsx` — assistant-message actions "Explain with an analogy" and "Compare with another concept" wired to the modals.
- `apps/web/src/components/chat/ChatInput.tsx` — visible accessible Socratic mode toggle (`aria-pressed`) plus `/socratic` slash command/prefix handling (prefix stripped before sending, flag forwarded).
- `apps/web/src/components/chat/ChatContainer.tsx` — Socratic state initialized from conversation root metadata or `tutorStyle === "socratic"` preference (preserves an explicit toggle across first-message root creation and chat switches), toggles update local root metadata immediately plus persist via `updateWorkspaceNodeMetadata` with visible failure rollback/alert, and forwards the effective `socraticMode`/`tutorStyle` on first-send, prepared-chat, resume-root, branch, and lesson-start paths.
- `apps/web/src/hooks/useChatStream.ts` — forwards `socratic_mode`/`tutor_style` in chat stream payload and writes `socraticMode` into first-message local root metadata.

### Tests & evidence
- `apps/api/tests/test_analogy_builder.py`, `test_comparison_challenge.py`, `test_socratic_chat.py` — deterministic fake-provider tests for generation, persistence, votes/framing influence, grading/idempotent attempts, validation, cross-workspace/viewer restrictions, 502 on provider failure, Socratic toggle/prefix/preference precedence/bound survival in both completion and stream paths.
- `apps/web/src/lib/__tests__/learning-modes-api.test.ts`
- `apps/web/src/components/chat/__tests__/analogy-builder.test.tsx`, `comparison-challenge.test.tsx`, `socratic-mode.test.tsx`
- `apps/web/src/components/chat/__tests__/socratic-lifecycle.test.tsx` — new regression coverage for explicit OFF/ON toggles across first-message root creation and follow-up payloads, resumed-root and branch sends carrying the conversation mode, and failed PATCH rollback/alert.
- `apps/web/src/components/chat/__tests__/chat-container.test.tsx` — added Socratic metadata initialization/persistence test.
- Existing `chat-input.test.tsx` / `learning-actions.test.tsx` / `design-contract.test.ts` remain green unchanged.
- `apps/api/tests/test_teach_back_migration.py`, `test_challenge_migration.py`, `test_study_planner_migration.py` — updated single-linear-head assertions to the new head `20261215_0013` after merging `origin/stage`.

## Commands run and results

```bash
# Merge current stage (c483350, BD-116); clean textual auto-merge; re-chained migration to 0013 after stage head 0012
git fetch origin && git merge --no-ff origin/stage -m "Merge origin/stage into agent/coder/bd-113-a7761e5cc2fb"
git mv apps/api/alembic/versions/20261215_0012_add_active_learning_modes.py \
  apps/api/alembic/versions/20261215_0013_add_active_learning_modes.py
# revision = "20261215_0013", down_revision = "20261215_0012"

ENVIRONMENT=test DATABASE_URL="postgresql+asyncpg://balveerd@localhost:5432/graphmind_bd113_rechain_test" \
  /Users/balveerd/Projects/AI/GraphMind/.venv/bin/python -m pytest \
  apps/api/tests/test_analogy_builder.py apps/api/tests/test_comparison_challenge.py \
  apps/api/tests/test_socratic_chat.py apps/api/tests/test_chat_stream.py \
  apps/api/tests/roadmap/test_prompt_contracts.py apps/api/tests/test_teach_back_migration.py \
  apps/api/tests/test_challenge_migration.py apps/api/tests/test_study_planner_migration.py -q
# 31 passed, 3 warnings (Starlette deprecated HTTP_422 constant; Alembic path_separator deprecation)

ENVIRONMENT=test DATABASE_URL="postgresql+asyncpg://balveerd@localhost:5432/graphmind_bd113_rechain_test" \
  /Users/balveerd/Projects/AI/GraphMind/.venv/bin/python -m pytest apps/api/tests -q
# 699 passed, 13 warnings

/Users/balveerd/Projects/AI/GraphMind/.venv/bin/ruff check apps/api/src \
  apps/api/tests/test_analogy_builder.py apps/api/tests/test_comparison_challenge.py \
  apps/api/tests/test_socratic_chat.py apps/api/tests/test_teach_back_migration.py \
  apps/api/tests/test_challenge_migration.py apps/api/tests/test_study_planner_migration.py
# All checks passed!

# Isolated DB graphmind_bd113_mig_test seeded with metadata (active-learning tables dropped) and stamped at stage head 0012
ENVIRONMENT=test DATABASE_URL="postgresql+asyncpg://balveerd@localhost:5432/graphmind_bd113_mig_test" \
  /Users/balveerd/Projects/AI/GraphMind/.venv/bin/python -m alembic upgrade head
# 20261215_0012 -> 20261215_0013 add active learning modes tables
ENVIRONMENT=test DATABASE_URL="postgresql+asyncpg://balveerd@localhost:5432/graphmind_bd113_mig_test" \
  /Users/balveerd/Projects/AI/GraphMind/.venv/bin/python -m alembic downgrade 20261215_0012
# 20261215_0013 -> 20261215_0012
ENVIRONMENT=test DATABASE_URL="postgresql+asyncpg://balveerd@localhost:5432/graphmind_bd113_mig_test" \
  /Users/balveerd/Projects/AI/GraphMind/.venv/bin/python -m alembic upgrade head
# 20261215_0012 -> 20261215_0013
ENVIRONMENT=test DATABASE_URL="postgresql+asyncpg://balveerd@localhost:5432/graphmind_bd113_mig_test" \
  /Users/balveerd/Projects/AI/GraphMind/.venv/bin/python -m alembic heads
# 20261215_0013 (head) — single linear head after 0012 study-planner/digest
# Verified analogies, analogy_votes, comparisons, comparison_attempts exist after upgrade

pnpm --filter @graphmind/web exec vitest run \
  src/components/chat/__tests__/socratic-lifecycle.test.tsx \
  src/components/chat/__tests__/socratic-mode.test.tsx \
  src/components/chat/__tests__/analogy-builder.test.tsx \
  src/components/chat/__tests__/comparison-challenge.test.tsx \
  src/components/chat/__tests__/chat-container.test.tsx \
  src/components/chat/__tests__/learning-actions.test.tsx \
  src/components/chat/__tests__/chat-input.test.tsx \
  src/lib/__tests__/learning-modes-api.test.ts \
  src/components/ui/__tests__/design-contract.test.ts \
  src/components/chat/__tests__/study-planner.test.tsx
# 10 files, 88 passed

pnpm --filter @graphmind/web exec vitest run
# 141 files, 767 passed

pnpm --filter @graphmind/web typecheck
# tsc --noEmit passed

pnpm --filter @graphmind/web lint
# passed (only pre-existing warnings in unrelated files)
```

## Limitations / follow-ups

- Modals are launched from assistant-message actions; a dedicated canvas node-menu entry point was not added (canvas node card menus are thread-level and outside the small-diff scope).
- Comparisons and analogies are per-user: other workspace members do not see another user's generated sets, votes, or attempts.
- Socratic mode persistence relies on conversation root node metadata (`socraticMode`), which requires a saved workspace chat; guest/local chats still honor the in-request toggle and `/socratic` prefix.
- Deterministic fake providers are used in all tests; no live provider keys or network calls were exercised.
- Socratic and comparison UI use a pending-provider error state (`502`) surfaced as inline feedback; no automatic retry/backoff.
- Reviewer non-blocking note remains: assistant-message learning actions are still shown to viewers and rely on backend 403 enforcement for write actions (same pattern as the existing flashcard trigger).
