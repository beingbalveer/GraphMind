# Code challenge node type with AI code review — 2026-12-15

Issue: BD-114. Branch: `agent/coder/bd-114` (targets `stage`).
Implementation follows FEATURE_RESEARCH §5.1 and the approved plan. Challenge
nodes are persisted as `assistant` conversation nodes with
`metadata.nodeType = "challenge"`, `metadata.challengeId`, and
`metadata.language`, backed by new `code_challenges` and
`challenge_submissions` tables. Generation and review use the existing
`ai_core.get_provider` abstraction with deterministic mocked providers in tests;
no live provider or network calls were made. No shared status docs were edited.

## What changed

**Backend**
- `apps/api/src/models/challenge.py`, `apps/api/src/models/__init__.py` —
  `CodeChallengeModel` (1:1 with a challenge node, linked to workspace and source
  node) and `ChallengeSubmissionModel` (saved code, `review_status`
  `completed`/`unavailable`, structured review JSON or safe error message).
- `apps/api/alembic/versions/20261215_0011_add_code_challenges.py` — additive,
  idempotent migration with cascade FKs and indexes; merged `origin/stage`
  (BD-109) and re-chained after `20261215_0010` (`add_teach_back_sessions`) as
  the single linear head `20261215_0011`.
- `apps/api/src/schemas/challenge.py` — generation, challenge, submission, and
  structured review schemas (summary / what is right / what is wrong / next
  steps), with BYOK provider config fields.
- `apps/api/src/services/challenge_service.py` — strict JSON generation/review
  parsers (fenced JSON tolerated, source and learner code delimited as untrusted
  data), prompt-injection boundary, provider configuration checks that reject
  missing keys and silent `MockProvider` fallback, honest provider-unavailable
  handling, persistence before review, and key-safe structured logging.
- `apps/api/src/routers/challenges.py`, `apps/api/src/main.py` — generation
  (`POST /api/v1/workspaces/{workspace_id}/nodes/{node_id}/challenges/generate`),
  read (`GET /api/v1/workspaces/{workspace_id}/challenges/{challenge_id}`), and
  submission/review
  (`POST /api/v1/workspaces/{workspace_id}/challenges/{challenge_id}/submissions`)
  with workspace RBAC (404/403) and honest 503/422/502 error contracts.
- `apps/api/tests/test_challenge_generation.py`,
  `apps/api/tests/test_challenge_endpoints.py`,
  `apps/api/tests/test_challenge_migration.py` — mocked-provider lifecycle,
  parser/prompt contracts, provider-unavailable and failure honesty (no key
  leakage), RBAC, cascade deletion, and migration freshness/idempotency/
  reversibility/single-head coverage.

**Frontend**
- `apps/web/src/lib/challengeApi.ts` — typed generated challenge, submission,
  and review client.
- `apps/web/src/components/challenges/CodeChallengeCard.tsx` — accessible amber
  challenge card with problem statement, language badge, monospace local editor,
  run-free submit, persisted review sections, honest unavailable feedback, and
  read-only viewer handling using shared primitives (`Surface`, `Badge`,
  `Button`, `Textarea`, `InlineFeedback`, `Skeleton`).
- `apps/web/src/components/chat/ChatMessage.tsx` — renders challenge nodes as
  the distinct challenge card and exposes "Create a code challenge" on eligible
  assistant nodes with inline failure feedback.
- `apps/web/src/components/chat/ChatContainer.tsx`,
  `apps/web/src/components/chat/SidePeekBranchSheet.tsx` — reuses existing
  provider-config plumbing and refreshes the active tree after creation.
- `apps/web/src/lib/canvas/types.ts`,
  `apps/web/src/lib/canvas/conversationProjection.ts`,
  `apps/web/src/components/canvas/CanvasCard.tsx`,
  `apps/web/src/components/canvas/ThreadGraphNode.tsx` — challenge canvas item
  projection linked to its source segment, with amber token treatment, code icon,
  and "Code challenge" label so meaning is not conveyed by color alone.
- `apps/web/src/app/globals.css` — light/dark semantic tokens `--challenge`,
  `--challenge-bg`, `--challenge-border` (`challenge-*` utilities).
- `apps/web/src/components/challenges/__tests__/code-challenge-card.test.tsx`,
  `apps/web/src/components/chat/__tests__/code-challenge-node.test.tsx`,
  `apps/web/src/lib/canvas/__tests__/conversationProjection.test.ts`,
  `apps/web/src/components/canvas/__tests__/canvas-card.test.tsx` — card render/
  submit/review/unavailable/read-only/error paths, chat action and challenge
  node rendering, canvas projection, and accessible challenge card treatment.
- `docs/quality/feature-code-challenge-node-2026-12-15.md` — this record.

## Review follow-up

- Fixed the blocking canvas projection regression: `splitChallengeNodes` in
  `conversationProjection.ts` now flattens challenge nodes out of the normal
  tree while reattaching their non-challenge children to the nearest
  non-challenge ancestor in sibling order; `extractConversationThreads` accepts
  forced branch roots so follow-up messages become anchored conversation
  branches instead of disappearing. Added a regression test covering
  `r → a → challenge c → u2 → a2` with all node IDs and containment links.
- Addressed review nits: `ThreadGraphNode` shares `isChallengeNode` and checks
  the last message for compatibility rendering; unknown model-supplied
  languages fall back to `python`; challenge messages no longer render an empty
  actions wrapper in `ChatMessage`.
- Merged `origin/stage` (BD-109) into the task branch and re-chained the
  additive migration as `20261215_0011` after `20261215_0010` (teach-back),
  keeping a single Alembic head. Updated head assertions in
  `test_challenge_migration.py` and `test_teach_back_migration.py`.

## Commands and results

Focused backend suite (isolated test DB; mocked providers only):

```bash
ENVIRONMENT=test DATABASE_URL="postgresql+asyncpg://balveerd@localhost:5432/graphmind_codex_roadmap_test" \
  /Users/balveerd/Projects/AI/GraphMind/.venv/bin/python -m pytest \
  apps/api/tests/test_challenge_generation.py \
  apps/api/tests/test_challenge_endpoints.py \
  apps/api/tests/test_challenge_migration.py -q
# 25 passed, 2 warnings in 14.38s (including test_teach_back_migration.py after re-chaining)
```

Targeted Ruff (new/changed backend files):

```bash
/Users/balveerd/Projects/AI/GraphMind/.venv/bin/ruff check \
  apps/api/src/models/challenge.py apps/api/src/schemas/challenge.py \
  apps/api/src/services/challenge_service.py apps/api/src/routers/challenges.py \
  apps/api/tests/test_challenge_generation.py apps/api/tests/test_challenge_endpoints.py \
  apps/api/tests/test_challenge_migration.py \
  apps/api/alembic/versions/20261215_0011_add_code_challenges.py \
  apps/api/src/main.py apps/api/src/models/__init__.py
# All checks passed!
```

Full backend suite (same isolated DB):

```bash
ENVIRONMENT=test DATABASE_URL="postgresql+asyncpg://balveerd@localhost:5432/graphmind_codex_roadmap_test" \
  /Users/balveerd/Projects/AI/GraphMind/.venv/bin/python -m pytest apps/api/tests -q
# 667 passed, 5 failed in 629.44s
```

The 5 failures were unrelated shared-database/timing failures in existing roadmap
and flashcard tests (`test_end_to_end.py`, `test_jobs_api.py`,
`test_lsi048_mock_evaluation.py`, `test_publication.py`, and
`test_flashcard_endpoints.py`), and all 5 passed when rerun individually:

```bash
ENVIRONMENT=test DATABASE_URL="postgresql+asyncpg://balveerd@localhost:5432/graphmind_codex_roadmap_test" \
  /Users/balveerd/Projects/AI/GraphMind/.venv/bin/python -m pytest \
  apps/api/tests/roadmap/test_end_to_end.py::test_researched_http_journey_survives_restart_and_preserves_learning \
  apps/api/tests/roadmap/test_jobs_api.py::test_owner_lifecycle_and_references \
  apps/api/tests/roadmap/test_lsi048_mock_evaluation.py::test_integrated_journey_grounded_roadmap_and_resumable_tutor_are_mock_only \
  apps/api/tests/roadmap/test_publication.py::test_two_publishers_commit_one_workspace \
  apps/api/tests/test_flashcard_endpoints.py::test_flashcard_cross_tenant_and_viewer_rbac -q
# 5 passed in 9.82s
```

Full-repository Ruff:

```bash
/Users/balveerd/Projects/AI/GraphMind/.venv/bin/ruff check apps/api/src apps/api/tests
# 3 pre-existing errors in untouched files:
#   apps/api/tests/test_branch_integrity.py (I001 import sort)
#   apps/api/tests/test_standalone_chat.py (I001 import sort, F401 unused import)
```

Focused frontend suite:

```bash
pnpm --filter @graphmind/web exec vitest run \
  src/components/challenges/__tests__/code-challenge-card.test.tsx \
  src/components/chat/__tests__/code-challenge-node.test.tsx \
  src/lib/canvas/__tests__/conversationProjection.test.ts \
  src/components/canvas/__tests__/canvas-card.test.tsx
# 4 files passed, 18 tests passed
```

Full frontend suite:

```bash
pnpm --filter @graphmind/web exec vitest run
# 134 files passed, 744 tests passed
```

Frontend typecheck:

```bash
pnpm --filter @graphmind/web typecheck
# passed (tsc --noEmit)
```

Review-follow-up targeted checks (after merging `origin/stage`):

```bash
# focused backend incl. teach-back migration (isolated test DB)
ENVIRONMENT=test DATABASE_URL="postgresql+asyncpg://balveerd@localhost:5432/graphmind_codex_roadmap_test" \
  /Users/balveerd/Projects/AI/GraphMind/.venv/bin/python -m pytest \
  apps/api/tests/test_challenge_generation.py \
  apps/api/tests/test_challenge_endpoints.py \
  apps/api/tests/test_challenge_migration.py \
  apps/api/tests/test_teach_back_migration.py -q
# 25 passed, 2 warnings in 14.38s

# merged stage teach-back backend tests
ENVIRONMENT=test DATABASE_URL="postgresql+asyncpg://balveerd@localhost:5432/graphmind_codex_roadmap_test" \
  /Users/balveerd/Projects/AI/GraphMind/.venv/bin/python -m pytest apps/api/tests/test_teach_back.py -q
# 6 passed, 1 warning in 20.23s

# focused web (4 files, 18 tests passed) and full web (134 files, 744 tests passed)
pnpm --filter @graphmind/web exec vitest run \
  src/lib/canvas/__tests__/conversationProjection.test.ts \
  src/components/canvas/__tests__/canvas-card.test.tsx \
  src/components/chat/__tests__/code-challenge-node.test.tsx \
  src/components/challenges/__tests__/code-challenge-card.test.tsx
pnpm --filter @graphmind/web exec vitest run
pnpm --filter @graphmind/web typecheck
# passed (tsc --noEmit)

/Users/balveerd/Projects/AI/GraphMind/.venv/bin/ruff check \
  apps/api/src/services/challenge_service.py apps/api/tests/test_challenge_generation.py \
  apps/api/tests/test_challenge_migration.py apps/api/tests/test_teach_back_migration.py \
  apps/api/alembic/versions/20261215_0011_add_code_challenges.py
# All checks passed!
```

No live provider, search, or external network calls were made by the new code
or tests. Challenge generation and review tests patch
`services.challenge_service.get_provider` and use deterministic fake
`GenerationResult` fixtures; unconfigured and silent-MockProvider fallback paths
are explicitly asserted.

## Limitations

- No code execution, judging, hidden tests, or grading (out of scope); the local
  editor is intentionally run-free and submissions are reviewed statically by
  the provider.
- No new URL route was added: challenge nodes render on the existing canonical
  `/w/{workspaceId}/chat/{chatId}` and `/canvas` routes and use existing `?node=`
  deep links.
- Browser/visual checks of light/dark appearance, axe, and real-provider review
  latency were not run; coverage is deterministic component/unit tests plus
  semantic token definitions. Real provider wiring uses the existing provider
  abstraction and reports honest 503/unavailable states when unconfigured.
- Generation/review prompts and parsers are unit-tested against mocked
  responses; live model output quality is not evaluated here.
