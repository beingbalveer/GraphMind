# BD-115 — Node Annotations & "Explain It Again Differently" Regeneration

**Date:** 2026-12-15 (updated 2026-12-16 after review follow-ups)
**Issue:** BD-115 (`01a278ec-6963-7b7d-934a-9a735b547e78`)
**Branch:** `agent/coder/bd-115`
**Base commit:** task started at `685269d4bd4e1a19e27999cd3f88de9647fb94dd`; merged latest `origin/stage` (`82e9352`) on 2026-12-16 (target merge branch: `stage`)
**Feature scope:** FEATURE_RESEARCH §6.2 (Node Annotation & Personal Notes) and §6.3 ("Explain It Again Differently" Regeneration).

## What changed

### Backend
- Added `NodeAnnotationModel` (`node_annotations` table) with `id`, `workspace_id`, `node_id`, `user_id`, `type` (`note|insight|confusion|mastery`), `content`, timestamps, cascade FKs, and workspace/user + node/user indexes.
- Added additive, idempotent Alembic migration `20261216_0008_bd115_annotations.py`, re-chained after the latest `stage` head `20261216_0007_bd127_audit_cmek` (single linear head).
- Added Pydantic schemas for annotation CRUD and re-explain (`apps/api/src/schemas/annotation.py`): note/insight require non-empty content; all content capped at 4000 chars; update requires at least one field.
- Added `AnnotationService` with ownership filters on every query/mutation (`user_id == current_user.id`) and node-in-workspace validation.
- Added annotation router under `/api/v1/workspaces/{workspace_id}`:
  - `GET /annotations` (caller's annotations across the workspace)
  - `GET/POST /nodes/{node_id}/annotations`
  - `PATCH/DELETE /nodes/{node_id}/annotations/{annotation_id}`
  - Reads use `require_workspace_read`; mutations use `require_workspace_write`; another user's annotation id returns 404.
- Added `ReexplainService` and `POST /api/v1/workspaces/{workspace_id}/nodes/{node_id}/reexplain` with `angle` in `simpler|technical|code_examples|visual|tutorial`, optional `provider`, `model`, `apiKey`, `baseUrl`.
  - Requires an existing assistant node with non-empty content and a non-null `parent_id` (root/user/system/empty nodes return 422).
  - Builds an angle-specific prompt from the source response plus its parent user prompt (bounded at `MAX_SOURCE_CHARS = 12_000`) and calls `get_provider(...).generate(...)` through the ai-core provider abstraction.
  - Persists only after successful non-empty generation: creates a new sibling assistant node via `WorkspaceService.add_node_and_edge` with `parent_id = source.parent_id` and metadata `{ reexplain: true, reexplainAngle, reexplainSourceNodeId }`, plus a `relation_type="reexplain"` edge from source to new sibling. The original node's content/metadata are never modified.
  - Missing-provider resolution falling back to `MockProvider` without explicit `provider="mock"` returns structured `503 MODEL_NOT_CONFIGURED`; provider/empty-generation failures return structured `502 GENERATION_FAILED`; no node is created on failure. Explicit `provider="mock"` remains supported for deterministic offline use.
- Registered annotation and re-explain routers in `apps/api/src/main.py`.

### Frontend
- Added `apps/web/src/lib/annotationApi.ts` (annotation CRUD, workspace annotation list, re-explain request, types/options).
- Added `useNodeAnnotations` hook for workspace annotation loading and create/update/delete state with error surfacing.
- Added `useChatStream` helper `insertPersistedNode` / pure `insertPersistedNodeIntoTree` to insert a persisted sibling into the local tree, update the parent's `childrenIds` without removing or overwriting the original, and select the new sibling.
- Added accessible `NodeAnnotations` panel and `AnnotationIndicator` using shared UI primitives (`Button`, `Textarea`, `SegmentedTabs`, `Badge`, `IconButton`, `ConfirmDialog`, `InlineFeedback`, `Surface`) and semantic tokens.
- Wired annotations and re-explain actions into `ChatMessage` (both user and assistant nodes), `ChatContainer`, and `SidePeekBranchSheet` (chat and side peek surfaces; side peek pushes the new sibling into its history stack).
- Added canvas indicator support via `GraphCanvas` → `ConversationCanvasCard` → `CanvasCard`.
- Re-explain dropdown on eligible assistant nodes lists all five angles, shows loading state and inline 503/502/error feedback through `ChatContainer`.

### Tests and evidence
- `apps/api/tests/test_annotations.py` — CRUD for all four types, validation contracts, per-user privacy isolation (including editor/viewer workspace roles), node/workspace cascade deletion.
- `apps/api/tests/test_reexplain.py` — all five angles create siblings with correct metadata/edges and untouched original nodes, prompt content/angle assertions, invalid source/node/angle rejection, 502 failure/empty generation without persistence, 503 missing-provider + explicit mock success, workspace authorization.
- `apps/api/tests/test_annotation_migration.py` — revision chain, idempotent upgrade, insert, idempotent downgrade.
- `apps/web/src/lib/__tests__/annotationApi.test.ts` — REST endpoint/payload/error contracts.
- `apps/web/src/components/annotations/__tests__/node-annotations.test.tsx` — panel add/edit/delete/validation, accessible labels/keyboard controls, chat user/assistant indicators, all five re-explain menu items, hidden states and inline errors, side-peek sibling push, canvas annotation collection, tree insertion preserving original.
- Updated `apps/web/src/components/canvas/__tests__/canvas-card.test.tsx` with canvas annotation indicator coverage.
- Updated existing `useChatStream` test mocks for the new `insertPersistedNode` return field.

## Review follow-up (2026-12-16, round 1)

- Merged `origin/stage` (`372eef2`) into `agent/coder/bd-115` and resolved conflicts in `apps/api/src/main.py`, `apps/api/src/models/__init__.py`, `apps/web/src/components/canvas/GraphCanvas.tsx`, `apps/web/src/components/canvas/ThreadGraphNode.tsx`, `apps/web/src/components/chat/ChatContainer.tsx`, and `apps/web/src/components/chat/ChatMessage.tsx`, preserving both the stage features (BD-109/110/113/114/116) and the BD-115 annotations/re-explain additions.
- Re-chained the node annotations migration after the latest stage head; updated `test_annotation_migration.py` and the linear-head assertions in `test_challenge_migration.py`, `test_study_planner_migration.py`, and `test_teach_back_migration.py`.
- Updated the partial `@/lib/apiClient` mocks in `chat-container.test.tsx` and `socratic-lifecycle.test.tsx` to provide the annotation `apiClient` methods so existing tests do not surface spurious annotation load errors.

## Review follow-up (2026-12-16, round 2)

- Merged current `origin/stage` (`44a349a`) into `agent/coder/bd-115` and resolved conflicts while preserving both sides:
  - `apps/api/src/main.py`: kept stage's `publications` router alongside `annotations` and `reexplain`.
  - `apps/api/tests/test_challenge_migration.py`, `test_study_planner_migration.py`, `test_teach_back_migration.py`: updated single linear-head assertions to `20261215_0017` (also updated `test_social_learning_migration.py`).
  - `apps/web/src/components/canvas/CanvasCard.tsx`: kept stage's `dimmed` prop/data attribute/opacity and the branch's `annotations` prop + `AnnotationIndicator`.
  - `apps/web/src/components/canvas/ThreadGraphNode.tsx`: kept stage's collapse UI (`ChevronDown`/`ChevronRight`, `collapsed`, `hiddenCount`, `onToggleCollapse`, `dimmed`) and passed the branch's `annotations` through to `CanvasCard`.
  - `apps/web/src/components/canvas/GraphCanvas.tsx`: kept stage's `CanvasLayout`/`graphViewState` imports and focus/collapse logic plus the branch's `annotationApi` import, `collectAnnotationsForNodeIds`, `annotationsByNode` prop, and `annotations={itemAnnotations}`.
  - `apps/web/src/components/chat/ChatContainer.tsx`: kept stage's `promptSuggestions`/`handleSuggestionSelect` block alongside `handleReexplain`.
- Re-chained the node annotations migration as `20261215_0017_add_node_annotations.py` after the latest stage head `20261215_0016`; updated `test_annotation_migration.py` path/assertions and linear-head assertions in `test_challenge_migration.py`, `test_social_learning_migration.py`, `test_study_planner_migration.py`, and `test_teach_back_migration.py`.
- Extended the partial `@/lib/apiClient` mock in stage-added `chat-shortcuts.test.tsx` to provide annotation `apiClient` methods so the full web suite stays free of spurious annotation load errors.

## Review follow-up (2026-12-16, round 3 — final re-chain)

- Merged current `origin/stage` (`a7f7a32`, onboarding career templates, head `20261215_0020_onboarding`) into `agent/coder/bd-115` and resolved conflicts while preserving both sides:
  - `apps/api/src/models/__init__.py`: kept `NodeAnnotationModel` and stage's `UserOnboardingProfile` exports.
  - `apps/web/src/components/canvas/CanvasCard.tsx`: kept stage's `locked`/`lockedLabel` props, lock icon, and `data-locked` styling alongside the branch's `annotations` prop and `AnnotationIndicator`.
  - `apps/api/tests/test_challenge_migration.py`, `test_social_learning_migration.py`, `test_study_planner_migration.py`, `test_teach_back_migration.py`: resolved head assertions to the new single head `20261215_0021`; also updated stage's `test_debate_weekly_report_migration.py` head assertion.
- Re-chained the node annotations migration as `20261215_0021_add_node_annotations.py` with `revision = "20261215_0021"`, `down_revision = "20261215_0020_onboarding"`; updated `test_annotation_migration.py` path/revision/down_revision.
- Verified on a fresh isolated DB: `alembic heads` → single `20261215_0021 (head)`; alembic upgrade → downgrade -1 → upgrade cycle recreated/dropped `node_annotations` and both indexes; all targeted backend/frontend checks, lint, typecheck, build, and full web suite pass.

## Review follow-up (2026-12-16, round 4 — serial wave re-chain)

- Merged current `origin/stage` (`82e9352`, BD-108 quiz, BD-122 auto-curriculum, BD-125 collaboration, BD-126 enterprise RBAC/SSO, BD-127 audit/CMEK) into `agent/coder/bd-115` and resolved all 10 conflicts keeping both sides:
  - `apps/api/src/main.py`: kept both `quiz` and `reexplain` router imports.
  - `apps/api/src/models/__init__.py`: kept `NodeAnnotationModel` and stage's `AuditChainHead`/`AuditLogEntry` exports plus `QuizSessionModel`.
  - `apps/web/src/components/chat/ChatContainer.tsx`: kept `quizGenerationConfig` alongside the annotation/re-explain props passed to `SidePeekBranchSheet`.
  - `apps/web/src/components/chat/ChatMessage.tsx`: kept the `QuizGenerationConfig` import, annotation imports, and both `isAnnotationsOpen` and `isQuickQuizOpen` state.
  - `apps/web/src/components/chat/SidePeekBranchSheet.tsx`: kept both `quizGenerationConfig` and annotation/re-explain props, imports, and destructuring.
  - `apps/api/tests/test_challenge_migration.py`, `test_debate_weekly_report_migration.py`, `test_social_learning_migration.py`, `test_study_planner_migration.py`, `test_teach_back_migration.py`: updated the single linear-head assertions to the new head.
- Re-chained the node annotations migration as `20261216_0008_bd115_annotations.py` with `revision = "20261216_0008_bd115_annotations"` (31 chars) and `down_revision = "20261216_0007_bd127_audit_cmek"`; updated `test_annotation_migration.py` path/revision/down_revision and every pinned single-head assertion (`test_challenge_migration.py`, `test_debate_weekly_report_migration.py`, `test_social_learning_migration.py`, `test_study_planner_migration.py`, `test_teach_back_migration.py`, `test_auto_curriculum_migration.py`, `test_enterprise_rbac_sso_migration.py`, `test_audit_cmek_migration.py`).
- Verified on a fresh isolated DB (`graphmind_bd115_r6_test`, `graphmind_bd115_r6_mig_test`):
  - `alembic heads` → `20261216_0008_bd115_annotations (head)` only.
  - Migration cycle: stamp `20261216_0007_bd127_audit_cmek` → `upgrade head` reached `20261216_0008_bd115_annotations` with `node_annotations` + both explicit indexes + pkey; `downgrade -1` returned to `20261216_0007_bd127_audit_cmek` and dropped `node_annotations`; second `upgrade head` recreated the table and both explicit indexes at `20261216_0008_bd115_annotations`.
  - Backend targeted suite (17 files, fresh isolated DB): **57 passed, 17 warnings in 20.08s**.
  - `ruff check` on all touched Python files: **All checks passed!**
  - Web `typecheck`: passed. Web `lint`: passed (pre-existing warnings only, plus stage's existing `QuickQuizSurface.tsx` unused argument warning).
  - Web targeted vitest (7 files): **43 tests passed**.
  - Web full vitest (`--minWorkers=2 --maxWorkers=4`): **188 test files, 1052 tests passed**.
  - `pnpm build`: passed (all routes generated).

## Changed files
- `apps/api/alembic/versions/20261216_0008_bd115_annotations.py` (new)
- `apps/api/src/models/annotation.py` (new)
- `apps/api/src/models/__init__.py`
- `apps/api/src/schemas/annotation.py` (new)
- `apps/api/src/services/annotation_service.py` (new)
- `apps/api/src/services/reexplain_service.py` (new)
- `apps/api/src/routers/annotations.py` (new)
- `apps/api/src/routers/reexplain.py` (new)
- `apps/api/src/main.py`
- `apps/api/tests/test_annotations.py` (new)
- `apps/api/tests/test_reexplain.py` (new)
- `apps/api/tests/test_annotation_migration.py` (new)
- `apps/api/tests/test_challenge_migration.py`
- `apps/api/tests/test_social_learning_migration.py`
- `apps/api/tests/test_study_planner_migration.py`
- `apps/api/tests/test_teach_back_migration.py`
- `apps/api/tests/test_debate_weekly_report_migration.py`
- `apps/api/tests/test_auto_curriculum_migration.py`
- `apps/api/tests/test_enterprise_rbac_sso_migration.py`
- `apps/api/tests/test_audit_cmek_migration.py`
- `apps/web/src/lib/annotationApi.ts` (new)
- `apps/web/src/hooks/useNodeAnnotations.ts` (new)
- `apps/web/src/hooks/useChatStream.ts`
- `apps/web/src/components/annotations/AnnotationIndicator.tsx` (new)
- `apps/web/src/components/annotations/NodeAnnotations.tsx` (new)
- `apps/web/src/components/annotations/__tests__/node-annotations.test.tsx` (new)
- `apps/web/src/components/chat/ChatMessage.tsx`
- `apps/web/src/components/chat/ChatContainer.tsx`
- `apps/web/src/components/chat/SidePeekBranchSheet.tsx`
- `apps/web/src/components/canvas/CanvasCard.tsx`
- `apps/web/src/components/canvas/GraphCanvas.tsx`
- `apps/web/src/components/canvas/ThreadGraphNode.tsx`
- `apps/web/src/components/canvas/__tests__/canvas-card.test.tsx`
- `apps/web/src/lib/__tests__/annotationApi.test.ts` (new)
- `apps/web/src/components/chat/__tests__/chat-container.test.tsx`
- `apps/web/src/components/chat/__tests__/chat-shortcuts.test.tsx`
- `apps/web/src/components/chat/__tests__/socratic-lifecycle.test.tsx`
- `apps/web/src/components/studio/__tests__/StudioNestedBranch.test.tsx`
- `apps/web/src/components/studio/__tests__/StudioTutorChat.test.tsx`
- `apps/web/src/components/studio/__tests__/StudioTutorProvider.test.tsx`
- `apps/web/src/components/studio/__tests__/StudioTutorRichReplies.test.tsx`
- `apps/web/src/components/studio/__tests__/accessibility-tutor.test.tsx`
- `docs/quality/feature-annotations-reexplain-2026-12-15.md` (this record)

## Commands and results

### Backend tests (new + affected suites)
Fresh dedicated isolated `*_test` database used to avoid stale schema and collisions with concurrent agents on shared test databases:

```bash
ENVIRONMENT=test DATABASE_URL="postgresql+asyncpg://balveerd@localhost:5432/graphmind_bd115_r5_test" \
  /Users/balveerd/Projects/AI/GraphMind/.venv/bin/python -m pytest \
  apps/api/tests/test_annotations.py \
  apps/api/tests/test_reexplain.py \
  apps/api/tests/test_annotation_migration.py \
  apps/api/tests/test_workspace_rbac.py \
  apps/api/tests/test_branch_integrity.py \
  apps/api/tests/test_flashcard_endpoints.py \
  apps/api/tests/test_teach_back_migration.py \
  apps/api/tests/test_challenge_migration.py \
  apps/api/tests/test_study_planner_migration.py \
  apps/api/tests/test_social_learning_migration.py \
  apps/api/tests/test_canvas_view_state_migration.py \
  apps/api/tests/test_canvas_topology_key_migration.py \
  apps/api/tests/test_debate_weekly_report_migration.py -q
```

Result: **48 passed, 13 warnings in 56.10s** (warnings are existing Starlette `HTTP_422_UNPROCESSABLE_ENTITY` deprecation notices and existing Alembic config deprecation notices).

### Ruff
```bash
/Users/balveerd/Projects/AI/GraphMind/.venv/bin/python -m ruff check \
  apps/api/src/models/annotation.py apps/api/src/models/__init__.py \
  apps/api/src/schemas/annotation.py apps/api/src/services/annotation_service.py \
  apps/api/src/services/reexplain_service.py apps/api/src/routers/annotations.py \
  apps/api/src/routers/reexplain.py apps/api/src/main.py \
  apps/api/alembic/versions/20261215_0021_add_node_annotations.py \
  apps/api/tests/test_annotations.py apps/api/tests/test_reexplain.py \
  apps/api/tests/test_annotation_migration.py \
  apps/api/tests/test_challenge_migration.py \
  apps/api/tests/test_social_learning_migration.py \
  apps/api/tests/test_study_planner_migration.py \
  apps/api/tests/test_teach_back_migration.py \
  apps/api/tests/test_debate_weekly_report_migration.py
```

Result: **All checks passed!**

### Alembic head
```bash
cd /<worktree>
/Users/balveerd/Projects/AI/GraphMind/.venv/bin/python -m alembic heads
```

Result: `20261215_0021 (head)` — single linear head after merging `origin/stage` (`a7f7a32`) and re-chaining after `20261215_0020_onboarding`, with no duplicate-revision warnings.

### Migration upgrade / downgrade / upgrade cycle (isolated `*_test` DB)
```bash
# Fresh DB graphmind_bd115_r5_mig_test: Base.metadata.create_all, drop node_annotations,
# alembic stamp 20261215_0020_onboarding, then:
ENVIRONMENT=test DATABASE_URL="postgresql+asyncpg://balveerd@localhost:5432/graphmind_bd115_r5_mig_test" \
  /Users/balveerd/Projects/AI/GraphMind/.venv/bin/python -m alembic upgrade head
ENVIRONMENT=test DATABASE_URL="postgresql+asyncpg://balveerd@localhost:5432/graphmind_bd115_r5_mig_test" \
  /Users/balveerd/Projects/AI/GraphMind/.venv/bin/python -m alembic downgrade -1
ENVIRONMENT=test DATABASE_URL="postgresql+asyncpg://balveerd@localhost:5432/graphmind_bd115_r5_mig_test" \
  /Users/balveerd/Projects/AI/GraphMind/.venv/bin/python -m alembic upgrade head
```

Result: upgrade reached `20261215_0021 (head)` with `node_annotations` + both indexes present; downgrade returned to `20261215_0020_onboarding` and dropped `node_annotations`; second upgrade recreated the table and both indexes at `20261215_0021 (head)`.

### Frontend typecheck
```bash
pnpm --filter @graphmind/web typecheck
```

Result: passed (no output, exit 0).

### Frontend lint
```bash
pnpm --filter @graphmind/web lint
```

Result: passed; only pre-existing warnings in existing files (`GraphCanvas.tsx` ref cleanup, `MindMapEdge.tsx`, `ChatContainer.tsx` unused `addNodeToWorkspace`, `FileLibraryView.tsx`, `BranchPromotionModal.tsx`).

### Frontend targeted tests
```bash
pnpm --filter @graphmind/web exec vitest run \
  src/lib/__tests__/annotationApi.test.ts \
  src/components/annotations/__tests__/node-annotations.test.tsx \
  src/components/chat/__tests__/chat-message.test.tsx \
  src/components/chat/__tests__/learning-actions.test.tsx \
  src/components/canvas/__tests__/knowledge-canvas.test.tsx \
  src/components/canvas/__tests__/canvas-card.test.tsx \
  src/components/chat/__tests__/chat-shortcuts.test.tsx
```

Result: **7 test files passed, 43 tests passed**.

### Frontend full suite
```bash
pnpm --filter @graphmind/web exec vitest run --minWorkers=2 --maxWorkers=4
```

Result: **177 test files passed, 987 tests passed**. Note: the default 8-worker invocation (`pnpm --filter @graphmind/web test`) was attempted twice and each run hit one different unrelated `waitFor` timeout flake under load (`prerequisite-validator.test.tsx` and `StudioTopicChatHistory.test.tsx`); both files pass in isolation and the full suite passes with bounded workers.

### Frontend production build
```bash
pnpm build
```

Result: **passed** (`@graphmind/shared` `tsc` and `@graphmind/web` `next build` compiled, typechecked, and generated all routes; only pre-existing lint warnings).

## Limitations / follow-ups
- Annotations are personal/private by design and are not included in workspace export endpoints (export changes were explicitly out of scope).
- Re-explain is limited to assistant nodes that have a parent prompt; root assistant nodes intentionally return 422 rather than creating a disconnected root.
- With no configured provider/BYOK key, re-explain fails safely with structured `503 MODEL_NOT_CONFIGURED` and creates no node; users can configure a provider in Settings or use the offline mock provider (`provider: "mock"`) for deterministic runs.
- Canvas annotation indicators aggregate counts/types across the messages represented by a canvas card; detailed annotation add/edit/delete happens on chat and side-peek message surfaces.
- No shared status docs (`docs/ROADMAP.md`, `docs/PRD.md`, `docs/integration/HANDOFF.md`, `docs/integration/LEARNING_STUDIO_BACKLOG.md`) were edited; final reconciliation is tracked by BD-130.
