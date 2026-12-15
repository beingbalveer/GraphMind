# Evidence — Active Learning Modes (BD-113)

- **Date:** 2026-12-15
- **Branch:** `agent/coder/bd-113` (base `8181b438ad4845e9c35aa0d6af1a3fce2b95c765`, targets `stage`)
- **Feature:** FEATURE_RESEARCH §5.2 Analogy Builder, §5.3 Socratic Dialogue Mode, §5.4 Concept Comparison Challenge

## What changed

### Backend
- `apps/api/src/models/learning_modes.py` — new `AnalogyModel`, `AnalogyVoteModel`, `ComparisonModel`, `ComparisonAttemptModel` with cascade FKs, per-user/item vote uniqueness, and idempotent client attempt uniqueness.
- `apps/api/src/models/__init__.py` — export new models.
- `apps/api/alembic/versions/20261215_0010_add_active_learning_modes.py` — additive migration chained after `20261016_0009`, with table-existence guards and downgrade drops.
- `apps/api/src/schemas/learning_modes.py` — camelCase request/response schemas and strict JSON draft validators with length caps.
- `apps/api/src/services/learning_modes_common.py` — shared provider key/config resolution and robust strict-JSON extraction.
- `apps/api/src/services/analogy_service.py` — provider-backed 2–3 analogy generation (prior resonated/not-resonated framing included in prompt), per-user persistence, vote upsert/clear.
- `apps/api/src/services/comparison_service.py` — provider-backed comparison + fill-in-the-blank generation, deterministic trim/case/punctuation grading, idempotent attempts, attempt history.
- `apps/api/src/services/tutoring_modes.py` — Socratic `/socratic` prefix parsing/stripping and tutor style resolution (explicit request toggle/style → prefix → explicit false → persisted preference).
- `apps/api/src/routers/learning_modes.py` — `/api/v1/workspaces/{workspace_id}/nodes/{node_id}/analogies` (GET, POST `/generate`, PUT/DELETE `/{item_id}/vote`) and `/api/v1/workspaces/{workspace_id}/comparisons` (GET, POST, GET `/{id}`, POST `/{id}/attempts`), all workspace-scoped with read/write role dependencies.
- `apps/api/src/main.py` — register both routers.
- `apps/api/src/routers/chat.py` — `socraticMode`/`tutorStyle` request fields, `/socratic` prefix stripping from model input, Socratic/concise/detailed directive appended after system-prompt bounding in both `/completions` and `/stream`.

### Frontend & shared
- `packages/shared/src/index.ts` — analogy/vote/comparison/attempt TypeScript contracts.
- `apps/web/src/lib/apiClient.ts` — added typed `put` helper.
- `apps/web/src/lib/learningModesApi.ts` — typed API client wrappers.
- `apps/web/src/components/learning/AnalogyModal.tsx` — load/persist analogies, generate/retry/error/empty states, accessible vote toggles with pressed state and live confirmation.
- `apps/web/src/components/learning/ComparisonModal.tsx` — source prefilled, accessible second-node selector from tree/workspace snapshot, saved comparison auto-load, side-by-side table, fill-in-the-blank submission with per-blank feedback, score live region, persisted attempt reload.
- `apps/web/src/components/chat/ChatMessage.tsx` — assistant-message actions "Explain with an analogy" and "Compare with another concept" wired to the modals.
- `apps/web/src/components/chat/ChatInput.tsx` — visible accessible Socratic mode toggle (`aria-pressed`) plus `/socratic` slash command/prefix handling (prefix stripped before sending, flag forwarded).
- `apps/web/src/components/chat/ChatContainer.tsx` — Socratic state initialized from conversation root metadata or `tutorStyle === "socratic"` preference, toggles persisted via `updateWorkspaceNodeMetadata`, sends `socraticMode`/`tutorStyle`.
- `apps/web/src/hooks/useChatStream.ts` — forwards `socratic_mode`/`tutor_style` in chat stream payload.

### Tests & evidence
- `apps/api/tests/test_analogy_builder.py`, `test_comparison_challenge.py`, `test_socratic_chat.py` — deterministic fake-provider tests for generation, persistence, votes/framing influence, grading/idempotent attempts, validation, cross-workspace/viewer restrictions, 502 on provider failure, Socratic toggle/prefix/preference precedence/bound survival in both completion and stream paths.
- `apps/web/src/lib/__tests__/learning-modes-api.test.ts`
- `apps/web/src/components/chat/__tests__/analogy-builder.test.tsx`, `comparison-challenge.test.tsx`, `socratic-mode.test.tsx`
- `apps/web/src/components/chat/__tests__/chat-container.test.tsx` — added Socratic metadata initialization/persistence test.
- Existing `chat-input.test.tsx` / `learning-actions.test.tsx` / `design-contract.test.ts` remain green unchanged.

## Commands run and results

```bash
ENVIRONMENT=test DATABASE_URL="postgresql+asyncpg://balveerd@localhost:5432/graphmind_active_learning_test" \
  /Users/balveerd/Projects/AI/GraphMind/.venv/bin/python -m pytest \
  apps/api/tests/test_analogy_builder.py apps/api/tests/test_comparison_challenge.py \
  apps/api/tests/test_socratic_chat.py apps/api/tests/test_chat_stream.py \
  apps/api/tests/roadmap/test_prompt_contracts.py -q
# 25 passed, 1 warning (Starlette deprecated HTTP_422 constant)

/Users/balveerd/Projects/AI/GraphMind/.venv/bin/ruff check apps/api/src \
  apps/api/tests/test_analogy_builder.py apps/api/tests/test_comparison_challenge.py \
  apps/api/tests/test_socratic_chat.py
# All checks passed!

ENVIRONMENT=test DATABASE_URL="postgresql+asyncpg://balveerd@localhost:5432/graphmind_active_learning_test" \
  /Users/balveerd/Projects/AI/GraphMind/.venv/bin/python -m alembic upgrade head
# 20261016_0009 -> 20261215_0010 add active learning modes tables

ENVIRONMENT=test DATABASE_URL="postgresql+asyncpg://balveerd@localhost:5432/graphmind_active_learning_test" \
  /Users/balveerd/Projects/AI/GraphMind/.venv/bin/python -m alembic downgrade 20261016_0009
ENVIRONMENT=test DATABASE_URL="postgresql+asyncpg://balveerd@localhost:5432/graphmind_active_learning_test" \
  /Users/balveerd/Projects/AI/GraphMind/.venv/bin/python -m alembic upgrade head
ENVIRONMENT=test DATABASE_URL="postgresql+asyncpg://balveerd@localhost:5432/graphmind_active_learning_test" \
  /Users/balveerd/Projects/AI/GraphMind/.venv/bin/python -m alembic heads
# 20261215_0010 (head)  — single linear head

pnpm --filter @graphmind/web exec vitest run \
  src/components/chat/__tests__/analogy-builder.test.tsx \
  src/components/chat/__tests__/socratic-mode.test.tsx \
  src/components/chat/__tests__/comparison-challenge.test.tsx \
  src/components/chat/__tests__/learning-actions.test.tsx \
  src/components/chat/__tests__/chat-input.test.tsx \
  src/lib/__tests__/learning-modes-api.test.ts \
  src/components/ui/__tests__/design-contract.test.ts
# 7 files, 50 passed

pnpm --filter @graphmind/web exec vitest run src/components/chat/__tests__/chat-container.test.tsx
# 25 passed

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
