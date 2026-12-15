# Feynman Mode ("Teach It Back") — 2026-12-15

Issue: BD-109 (`[Phase7] Feynman teach-back mode with structured evaluation loop`)
Branch: `agent/coder/bd-109` (targets `stage`, starting from `98d5a22d3318f373bf12be8f95cb89edc98bee65`)
Baseline `origin/stage` fetched before handoff: `24d4801` (no merge needed; branch contains it).

## What changed

- **Persistence + additive migration**
  - `apps/api/src/models/teach_back.py` — `teach_back_sessions` (`tb_…`,
    `active|completed` check constraint, owner/workspace/node cascades,
    `completed_by_evaluation_id` FK) and `teach_back_evaluations`
    (`tbe_…`, unique `(session_id, revision)`, JSON evaluation payload,
    server-computed `adequate`, provider/model metadata).
  - `apps/api/src/models/__init__.py` — exports the new models.
  - `apps/api/alembic/versions/20261215_0010_add_teach_back_sessions.py` —
    additive, idempotent migration chained after `20261016_0009`.
- **API + domain service**
  - `apps/api/src/schemas/teach_back.py` — camelCase request/response contracts,
    strict extra-forbid request payloads, trimmed explanation (1–8000 chars),
    structured evaluation payload validation.
  - `apps/api/src/services/teach_back_service.py` — owner/workspace/node-scoped
    sessions, monotonic revision locking, structured provider evaluation with
    strict JSON recovery/validation, server adequacy guard
    (`verdict == adequate` with no gaps and no jargon), progressive-teaching
    prompt contract, fenced untrusted lesson/explanation/prior-evaluation data,
    retryable 502 on provider/parse failure (no persisted row), clean 503 when a
    non-mock provider has no resolved key, learner-triggered completion only from
    the latest adequate persisted evaluation (409 otherwise), no API-key
    persistence/logging.
  - `apps/api/src/routers/teach_back.py` — `/teach-back/sessions`,
    `/sessions/{id}`, `/sessions/{id}/evaluations`, `/sessions/{id}/complete`
    with workspace read/write RBAC and owner scoping.
  - `apps/api/src/main.py` — router registration.
  - `apps/api/tests/test_teach_back.py` — lifecycle/persistence, good/partial/
    jargon-heavy/contradictory fixtures, prompt boundary and progressive
    teaching constraints, no-secret-leak check, provider failures (502/503, no
    row), owner scoping, editor/viewer/intruder RBAC, validation contracts.
  - `apps/api/tests/test_teach_back_migration.py` — single Alembic head chain,
    idempotent upgrade/downgrade, table/column/constraint checks.
- **Web API + shared types**
  - `packages/shared/src/index.ts` — teach-back domain types.
  - `apps/web/src/lib/teachBackApi.ts` — encoded session/evaluation endpoints
    with `AbortSignal` support for reads and BYOK provider config passthrough.
- **Accessible UI + triggers**
  - `apps/web/src/components/teachback/TeachBackModal.tsx` — shared `Modal`,
    `Badge`, `Button`, `Textarea`, `InlineFeedback`, `Skeleton`, `Surface`
    primitives; loading/error/retry, empty/start, evaluating state, structured
    feedback sections (what you got right, jargon to examine, gaps, probing
    questions, verdict badge, revision), editable revisions with preserved
    history, disabled-completion reason, completed state, read-only viewer state
    with no dead controls, semantic tokens and `aria-live` updates.
  - `apps/web/src/components/teachback/__tests__/TeachBackModal.test.tsx` — 8 UI
    tests covering load retry, start/validation, partial/jargon/adequate
    rendering, revision history, error-preserving retry, completion gating and
    completed state, read-only/403 behavior.
  - `apps/web/src/components/chat/ChatMessage.tsx` — `teach_back` learning
    action opens the modal instead of sending a branch prompt; explicit
    per-message "Teach this topic back" trigger (also works in side-peek).
  - `apps/web/src/components/chat/ChatContainer.tsx` — passes existing LLM BYOK
    generation config to the canvas teach-back path.
  - `apps/web/src/components/canvas/ThreadGraphNode.tsx`,
    `apps/web/src/components/canvas/GraphCanvas.tsx` — per-card "Teach it back"
    menu action wired to `TeachBackModal`; hidden during read-only timeline replay.
  - `apps/web/src/components/chat/__tests__/learning-actions.test.tsx`,
    `apps/web/src/components/canvas/__tests__/canvas-interactions.test.tsx` —
    updated/added chat and canvas trigger tests.
- This evidence record.

No shared status files (`docs/ROADMAP.md`, `docs/PRD.md`,
`docs/integration/HANDOFF.md`, `docs/integration/LEARNING_STUDIO_BACKLOG.md`)
were edited.

## Commands and results

Backend tests used the existing repository virtualenv interpreter from the
worktree root and only the isolated `graphmind_bd109_test` database; no live
provider or network calls were made.

```bash
ENVIRONMENT=test DATABASE_URL="postgresql+asyncpg://balveerd@localhost:5432/graphmind_bd109_test" \
  /Users/balveerd/Projects/AI/GraphMind/.venv/bin/python -m pytest \
  apps/api/tests/test_teach_back.py apps/api/tests/test_teach_back_migration.py -q
# 8 passed (1 deprecation warning from existing Starlette 422 constant style)
```

```bash
ENVIRONMENT=test DATABASE_URL="postgresql+asyncpg://balveerd@localhost:5432/graphmind_bd109_test" \
  /Users/balveerd/Projects/AI/GraphMind/.venv/bin/python -m pytest \
  apps/api/tests/test_teach_back.py apps/api/tests/test_teach_back_migration.py \
  apps/api/tests/test_flashcard_endpoints.py apps/api/tests/test_flashcard_cascade.py \
  apps/api/tests/test_workspace_rbac.py -q
# 18 passed
```

```bash
/Users/balveerd/Projects/AI/GraphMind/.venv/bin/ruff check \
  apps/api/src/models/teach_back.py apps/api/src/models/__init__.py \
  apps/api/src/schemas/teach_back.py apps/api/src/services/teach_back_service.py \
  apps/api/src/routers/teach_back.py apps/api/src/main.py \
  apps/api/alembic/versions/20261215_0010_add_teach_back_sessions.py \
  apps/api/tests/test_teach_back.py apps/api/tests/test_teach_back_migration.py
# All checks passed
```

```bash
/Users/balveerd/Projects/AI/GraphMind/.venv/bin/python -m alembic -c alembic.ini heads
# 20261215_0010 (head)
```

Frontend (worktree web package):

```bash
pnpm --filter @graphmind/web exec vitest run \
  src/components/teachback \
  src/components/chat/__tests__/learning-actions.test.tsx \
  src/components/canvas/__tests__/canvas-interactions.test.tsx \
  src/components/chat/__tests__/auxiliary-panels.test.tsx \
  src/components/chat/__tests__/chat-message.test.tsx
# 5 test files passed, 34 tests passed
```

```bash
pnpm --filter @graphmind/web typecheck
# tsc --noEmit passed
```

```bash
pnpm --filter @graphmind/web lint
# next lint completed with no errors (only pre-existing warnings in unrelated files)
```

```bash
pnpm --filter @graphmind/web build
# Next.js production build succeeded (7 static pages generated)
```

## Covered behavior

- Start → evaluate → revise → complete persists across requests and reloads,
  preserving ordered evaluation history and monotonic revisions.
- Deterministic fake-provider fixtures cover adequate, partial, jargon-heavy,
  and contradictory (`adequate` verdict with gaps) outputs; contradictions are
  stored as not adequate and cannot unlock completion.
- Completion is learner-triggered and rejected until the latest persisted
  evaluation is adequate; no concept mastery or topic progress is mutated.
- Prompt contains progressive-teaching constraints (evaluate only learner's
  own words, never claim mastery, don't dump full answer, probing questions)
  and fences lesson, explanation, and prior evaluations as untrusted data.
- Cross-workspace, cross-node, other-user, viewer, and intruder access paths
  are covered; sessions are owner-scoped and 404 when out of scope; viewers
  cannot create/evaluate/complete.
- API keys are not returned, persisted, or included in prompts.

## Limitations

- All provider evaluations in tests are deterministic mocks; no live provider
  evaluation or external deployment was performed.
- Manual visual light/dark and keyboard walkthroughs were not performed in this
  headless run; accessibility is covered by role/label assertions and shared
  primitives, and `next build`/`next lint`/`tsc` passed.
- Completion records evidence for the specific explanation only; it
  deliberately does not auto-update concept mastery, topic completion, or any
  mastery-signal surface.
- No dedicated roadmap/studio surface was added beyond chat and canvas node
  triggers, per plan scope.
