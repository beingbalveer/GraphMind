# Prerequisite Gates & Concept Prerequisite Validator — 2026-12-15

Branch: `agent/coder/bd-118` (targets `stage`). Issue: BD-118.
After review sent the issue back, `origin/stage` was merged into this branch
first at `6178ae9` (BD-112/113/114/116, head migration `20261215_0013`), again
at `372eef2` (BD-110 mastery heatmap/depth), and most recently at `8e233e5`
(BD-111 learning dashboard/streaks, head migration `20261215_0017`). The
additive self-assessment migration is now `20261215_0018`, chained after
`20261215_0017`, so there is one linear Alembic head.

## Latest review follow-up (2026-12-16)

- Merged current `origin/stage` (`8e233e5`) into the branch and resolved all
  six conflicts:
  - `apps/api/src/schemas/curriculum.py` keeps both `CurriculumView.gates` and
    stage's `forked_from`.
  - `apps/web/src/lib/roadmapTypes.ts` keeps both `gates` and stage's
    `forkedFrom`.
  - `apps/web/src/components/canvas/CanvasCard.tsx` keeps prerequisite
    `locked`/`lockedLabel`/`data-locked`/`opacity-60` alongside stage's
    `dimmed`/`data-canvas-node-card`/`data-dimmed`/`opacity-40` and existing
    heat/aria handling.
  - `apps/api/tests/test_challenge_migration.py`,
    `test_study_planner_migration.py`, and `test_teach_back_migration.py` keep
    one linear-head assertion plus the self-assessment chain assertion.
- Renamed the self-assessment migration to
  `20261215_0018_add_topic_self_assessments.py` with
  `revision = "20261215_0018"` / `down_revision = "20261215_0017"`, and updated
  all linear-head assertions (`test_challenge_migration.py`,
  `test_study_planner_migration.py`, `test_teach_back_migration.py`,
  `test_social_learning_migration.py`) to `20261215_0018`.
- Stabilized the chat prerequisite-validator web test by awaiting the loaded
  workspace heading before clicking a starter prompt; the merged
  `ChatContainer` initializes workspace state asynchronously.

## Prior review follow-up (2026-12-15)

- Merged `origin/stage` (`6178ae9`, then `372eef2`) into the branch and
  resolved conflicts in `apps/web/src/components/canvas/CanvasCard.tsx` (kept
  BD-112 challenge styling/`Code2` and BD-110 heat/depth indicators alongside
  prerequisite lock state),
  `apps/web/src/components/chat/ChatContainer.tsx` (kept BD-113
  `socraticModeError` alongside prerequisite guidance), and
  `apps/api/tests/test_teach_back_migration.py`.
- Renumbered the self-assessment migration as stage advanced and updated the
  linear-head assertions in the migration test files accordingly (final
  revision after the latest stage merge: `20261215_0018`, chained after
  `20261215_0017`).
- Fixed `PrerequisiteValidationRequest.prompt` validation so non-string values
  (`123`, `["a"]`, `{"a": 1}`) return 422 instead of 500; added API test
  coverage.
- Cleared stale chat guidance when a later validation request fails and opened
  the prerequisite topic brief directly for read-only viewers; both covered in
  `prerequisite-validator.test.tsx`.

## What changed

- `apps/api/src/models/roadmap.py` — added `TopicSelfAssessment` keyed by
  roadmap/topic/owner with `ready | needs_practice` status and timestamps.
- `apps/api/src/models/__init__.py` — registered the new ORM model.
- `apps/api/alembic/versions/20261215_0018_add_topic_self_assessments.py` —
  additive, inspector-guarded migration chained after latest `stage` head
  `20261215_0017` (learning dashboard/streaks); creates
  `topic_self_assessments` with identity/owner cascades, status check constraint,
  and owner index; downgrade drops the table/index.
- `apps/api/src/schemas/curriculum.py` — added additive `PrerequisiteRef`,
  `TopicGateState`, self-assessment request/data, validator request/result
  schemas; extended `CurriculumView` with `gates`, and `TopicBrief` with `gate`,
  `missingPrerequisites`, and `selfAssessment` (all defaulted for old clients).
- `apps/api/src/services/roadmap/prerequisites.py` — new `PrerequisiteService`:
  derives gates on read from the active revision's direct `prerequisite`
  relations plus persisted evidence (completed progress, correct practice
  `KnowledgeCheck`, latest `ready` self-assessment, or exact normalized
  workspace `ConceptModel` mastery `mastered`/`quizzed`/confidence ≥ 0.8).
  Gates are deterministic, revocable, bounded, and ignore missing/archived
  prerequisite items without dead actions. Added self-assessment upsert and
  deterministic prompt/title-token advisory validation bounded to 5 topics,
  10 missing prerequisites, and 40 prompt tokens.
- `apps/api/src/services/roadmap/curriculum_repository.py` — computes and
  embeds gates in `CurriculumView` and brief gate/missing/self-assessment data
  in `TopicBrief`.
- `apps/api/src/routers/curriculum.py` — added write endpoint
  `POST /api/v1/workspaces/{workspace_id}/roadmap/topics/{topic_id}/self-assessment`
  and read endpoint
  `POST /api/v1/workspaces/{workspace_id}/roadmap/prerequisites/validate`
  using existing roadmap read/write actor dependencies.
- `apps/api/src/services/roadmap/conversation_context.py` — injects advisory
  missing-prerequisite guidance into verified general-chat roadmap context,
  explicitly never refusing/blocking the learner.
- `apps/api/src/services/roadmap/tutor.py` — adds `prerequisiteGate` and
  `prerequisiteGuidance` to verified lesson context plus an advisory-only
  system-prompt instruction.
- `apps/web/src/lib/roadmapTypes.ts` — camelCase gate/validator/self-assessment
  contracts and additive fields on `CurriculumView`/`TopicBrief`.
- `apps/web/src/lib/roadmapApi.ts` — added `validatePrerequisites` and
  `setTopicSelfAssessment` helpers.
- `apps/web/src/components/roadmap/PrerequisiteGuidance.tsx` — shared semantic-
  token guidance card naming prerequisites, with working "Explore …" actions
  and advisory-only copy.
- `apps/web/src/components/roadmap/TopicRow.tsx` — locked/dimmed styling,
  visible Lock icon/text with missing prerequisite names, accessible row label,
  and reduced-motion-safe unlock transition.
- `apps/web/src/components/roadmap/TopicBriefDrawer.tsx` — displays lock status,
  guidance, working prerequisite-brief navigation, and explicit
  self-assessment controls (`I already know this` / `Not yet`) with pending and
  error states; refreshes brief/dependents after evidence changes; keeps
  guidance and lesson start available.
- `apps/web/src/components/roadmap/RoadmapWorkspace.tsx` — passes active gate
  state to every topic row.
- `apps/web/src/components/canvas/CanvasCard.tsx` and
  `apps/web/src/components/roadmap/RoadmapCanvas.tsx` — locked/dimmed canvas
  nodes with Lock icon/text, accessible locked label, and reduced-motion-safe
  transition.
- `apps/web/src/components/chat/ChatContainer.tsx` — advisory validator
  guidance above the composer for selected-topic/prompt/topic-session turns;
  message sending and input remain enabled; actions open the prerequisite
  lesson for writers or the topic brief drawer directly for read-only viewers;
  failures degrade silently and clear stale guidance.
- `apps/api/tests/roadmap/test_prerequisites.py` — 13 backend tests for gate
  states, chain unlock/relock via completion, correct practice checks,
  self-assessment persistence/revocation, normalized/scoped concept matching,
  validator explicit/prompt behavior and bounded degradation, archived/missing
  prerequisites, chat/tutor advisory context, and HTTP API/auth boundaries.
- `apps/web/src/components/roadmap/__tests__/prerequisite-gates.test.tsx` — 6
  web tests for locked/unlocked rows, canvas nodes, shared guidance/action,
  prerequisite brief navigation, self-assessment pending/unlock/error states,
  reduced-motion classes, and semantic token usage.
- `apps/web/src/components/chat/__tests__/prerequisite-validator.test.tsx` — 5
  web tests for non-blocking chat guidance, selected-topic context, working
  prerequisite action, direct topic-brief opening for read-only viewers,
  silent failure degradation, and clearing stale guidance.
- `apps/api/tests/test_teach_back_migration.py`,
  `apps/api/tests/test_challenge_migration.py`,
  `apps/api/tests/test_study_planner_migration.py`, and
  `apps/api/tests/test_social_learning_migration.py` — updated the linear
  alembic-head assertions to the new single head `20261215_0018` after merging
  `origin/stage` and re-chaining the self-assessment migration after
  `20261215_0017`.

No shared status docs (`docs/ROADMAP.md`, `docs/PRD.md`,
`docs/integration/HANDOFF.md`, `docs/integration/LEARNING_STUDIO_BACKLOG.md`)
were edited. No live provider/search calls or external deployment were used.

## Tests added / covered

- Gate evaluation: unlocked topics without prerequisites; direct missing
  prerequisites listed with id/title; `t1 → t2 → t3` chain unlock/relock;
  completion revocation; practice `correct=True` unlock (incorrect/reflection do
  not); self-assessment `ready` unlock and `needs_practice` relock; concept
  mastery exact normalized matching and workspace scoping; archived/ghost
  prerequisite safety.
- Validator: explicit topic id/list, deterministic title/token prompt match,
  partial-word no-match, unrelated prompt silent empty result, revocation after
  completion, unknown topic 404, bounded results.
- Context: persisted chat context and tutor context include advisory guidance
  naming missing prerequisites without blocking language.
- API/auth: owner/viewer can read gates and validate; viewer gets 403 on
  self-assessment write; outsider denied; invalid status 422; malformed
  non-string validator prompt 422; unknown topic 404.
- Web: accessible lock labels/text and dimming; guidance action opens
  prerequisite brief; self-assessment pending/error/persisted unlock refresh;
  chat guidance non-blocking send and prerequisite lesson action; reduced-motion
  classes and semantic design tokens.

## Commands and results

Database/migration (isolated test DBs; no live data):

```bash
ENVIRONMENT=test DATABASE_URL="postgresql+asyncpg://balveerd@localhost:5432/graphmind_bd118_r2_test" \
  /Users/balveerd/Projects/AI/GraphMind/.venv/bin/python -m alembic heads
# 20261215_0018 (head)  — single linear head
```

Migration create/downgrade/re-upgrade was exercised on an isolated
`graphmind_bd118_r2_migration_test` database seeded with application metadata
minus `topic_self_assessments` and stamped at `20261215_0017`:
`alembic upgrade head` applied `20261215_0017 -> 20261215_0018` creating
`topic_self_assessments`; `alembic downgrade 20261215_0017` dropped only that
table and returned to `20261215_0017`; re-upgrade recreated it and `alembic
current` reported `20261215_0018 (head)`.

Backend targeted tests:

```bash
ENVIRONMENT=test DATABASE_URL="postgresql+asyncpg://balveerd@localhost:5432/graphmind_codex_roadmap_test" \
  /Users/balveerd/Projects/AI/GraphMind/.venv/bin/python -m pytest \
  apps/api/tests/roadmap/test_progress.py apps/api/tests/roadmap/test_curriculum_api.py \
  apps/api/tests/roadmap/test_tutor.py apps/api/tests/roadmap/test_checks.py -q
# 33 passed
```

```bash
ENVIRONMENT=test DATABASE_URL="postgresql+asyncpg://balveerd@localhost:5432/graphmind_codex_roadmap_test" \
  /Users/balveerd/Projects/AI/GraphMind/.venv/bin/python -m pytest \
  apps/api/tests/roadmap/test_prerequisites.py -q
# 13 passed
```

After merging current `origin/stage` (`8e233e5`), the full backend suite was
run on a fresh isolated `graphmind_bd118_r2_test` database:

```bash
ENVIRONMENT=test DATABASE_URL="postgresql+asyncpg://balveerd@localhost:5432/graphmind_bd118_r2_test" \
  /Users/balveerd/Projects/AI/GraphMind/.venv/bin/python -m pytest apps/api/tests -q
# 774 passed, 14 warnings (linear-head assertions updated to 20261215_0018)
```

Lint / type checks:

```bash
/Users/balveerd/Projects/AI/GraphMind/.venv/bin/python -m ruff check \
  apps/api/src/models/roadmap.py apps/api/src/models/__init__.py \
  apps/api/src/schemas/curriculum.py apps/api/src/services/roadmap/prerequisites.py \
  apps/api/src/services/roadmap/curriculum_repository.py apps/api/src/routers/curriculum.py \
  apps/api/src/services/roadmap/conversation_context.py apps/api/src/services/roadmap/tutor.py \
  apps/api/alembic/versions/20261215_0018_add_topic_self_assessments.py \
  apps/api/tests/roadmap/test_prerequisites.py \
  apps/api/tests/test_teach_back_migration.py
# All checks passed (run over all changed Python files via git diff origin/stage...HEAD -- '*.py')
```

```bash
/Users/balveerd/Projects/AI/GraphMind/.venv/bin/python -m mypy \
  apps/api/src/services/roadmap/prerequisites.py apps/api/src/schemas/curriculum.py \
  apps/api/src/models/roadmap.py --config-file pyproject.toml
# Success: no issues found in 3 source files
```

Scoped mypy over the full changed backend set reported only three pre-existing
errors on untouched logic (`curriculum_repository.py:291` returning Any from
`_write_revision`, and `routers/curriculum.py:331/338` returning Any from
`revision_history`/`archived_topics`).

Web checks:

```bash
pnpm --filter @graphmind/web typecheck
# passed
```

```bash
pnpm --filter @graphmind/web exec vitest run \
  src/components/roadmap/__tests__/prerequisite-gates.test.tsx \
  src/components/roadmap/__tests__/topic-learning.test.tsx \
  src/components/roadmap/__tests__/roadmap-journey.test.tsx \
  src/components/roadmap/__tests__/roadmap-workspace.test.tsx \
  src/components/chat/__tests__/prerequisite-validator.test.tsx \
  src/components/chat/__tests__/chat-container.test.tsx
# 6 test files passed, 53 tests passed
```

```bash
pnpm --filter @graphmind/web exec vitest run --maxWorkers=1 --minWorkers=1 --retry=1
# 167 test files passed, 922 tests passed
```

After merging current `origin/stage` (`8e233e5`) and resolving all conflicts,
`pnpm --filter @graphmind/web typecheck` passed, the targeted suite above
passed (6 files, 53 tests), and the full serial Vitest suite passed
(167 files, 922 tests).

## Limitations

- All verification is deterministic and headless; no live LLM/search provider
  calls, network fetches, or external deployment were used.
- Validator matching is deterministic normalized title/token matching against
  active topics (no embeddings or semantic model); it is bounded to 5 topics,
  10 missing prerequisites, and 40 prompt tokens per request. Unrelated prompts
  return an empty advisory result.
- Gate evidence reads existing mastery/progress/checks/self-assessment only; no
  new background job or mastery auto-write was added.
- Unlock transitions use CSS with `motion-reduce:transition-none` and the app's
  existing `prefers-reduced-motion` / `data-reduced-motion` global rules; no
  non-reduced-motion visual browser inspection was performed because there is no
  running dev server in this environment. Light/dark compliance is via semantic
  tokens (`bg-background-secondary`, `border-border-subtle`, etc.).
