# Progressive Teaching Guidance — 2026-12-15

Branch: `agent/coder/bd-102` (targets `stage`). Issue: BD-102.

## What changed

- `apps/api/skills/guided-tutoring/SKILL.md` — explicitly requires progressive
  teaching: start from the simplest useful, accurate model; add one explained
  conceptual layer at a time with why it is needed, how it works, how it connects
  to what came before, and its simplifications and limits; adapt the starting point
  and pace to demonstrated learner knowledge and revisit prerequisites; evolve one
  worked example or visual across layers when helpful; use lightweight prediction,
  explanation, or application checks only when useful; never claim mastery or imply
  one lesson completes the topic; keep learner-controlled completion and the
  untrusted-source boundary.
- `apps/api/src/services/roadmap/tutor.py` — the lesson system prompt now enforces
  progressive teaching server-side alongside the skill content, preserving the
  untrusted-reference boundary and learner-controlled completion.
- `apps/api/src/services/roadmap/prompts.py` — `topic_details`, `compose`, and
  `validate` guidance align lesson briefs, objectives, exercises, and quality review
  with progressive layers, example/visual continuity, learner adaptation, and honest
  mastery claims. Output schemas and stage contracts are unchanged.
- `apps/api/src/routers/chat.py` — `DEFAULT_LEARNING_SYSTEM_PROMPT` aligns ordinary
  educational chat with the same principles while keeping it lightweight and
  non-rigid for simple requests.
- `apps/api/skills/curriculum-design/SKILL.md` — topic brief and exercise guidance
  matches the progressive structure and honest mastery wording.

No shared status files (`docs/ROADMAP.md`, `docs/integration/HANDOFF.md`,
`docs/integration/LEARNING_STUDIO_BACKLOG.md`, `docs/PRD.md`) were edited.

## Tests added

- `apps/api/tests/roadmap/test_prompt_contracts.py` — prompt-contract checks for the
  default chat prompt, roadmap lesson guidance and schemas, topic-details stage
  system prompt, and guided-tutoring skill content.
- `apps/api/tests/roadmap/test_tutor.py` — asserts the tutor system prompt injects
  the progressive-teaching contract and skill while preserving the untrusted
  reference-data boundary.
- `apps/api/tests/test_skill_service.py` — asserts the roadmap-scoped registry loads
  `guided-tutoring` and `curriculum-design` with the required progressive guidance.

## Commands and results

The worktree was created without a populated `.venv`; tests ran with the existing
repository virtualenv interpreter from the worktree root so `pythonpath` in
`pyproject.toml` resolved worktree sources.

```bash
ENVIRONMENT=test DATABASE_URL="postgresql+asyncpg://balveerd@localhost:5432/graphmind_codex_roadmap_test" \
  /Users/balveerd/Projects/AI/GraphMind/.venv/bin/python -m pytest \
  apps/api/tests/test_test_database_guard.py -q
# 7 passed
```

```bash
ENVIRONMENT=test DATABASE_URL="postgresql+asyncpg://balveerd@localhost:5432/graphmind_codex_roadmap_test" \
  /Users/balveerd/Projects/AI/GraphMind/.venv/bin/python -m pytest \
  apps/api/tests/test_skill_service.py apps/api/tests/roadmap/test_tutor.py \
  apps/api/tests/roadmap/test_prompt_contracts.py apps/api/tests/roadmap/test_checks.py \
  apps/api/tests/roadmap/test_curriculum_api.py -q
# 39 passed
```

```bash
ENVIRONMENT=test DATABASE_URL="postgresql+asyncpg://balveerd@localhost:5432/graphmind_codex_roadmap_test" \
  /Users/balveerd/Projects/AI/GraphMind/.venv/bin/python -m pytest apps/api/tests/roadmap -q
# 466 passed
```

```bash
/Users/balveerd/Projects/AI/GraphMind/.venv/bin/ruff check \
  apps/api/src/services/roadmap/tutor.py apps/api/src/services/roadmap/prompts.py \
  apps/api/src/routers/chat.py apps/api/tests/roadmap/test_tutor.py \
  apps/api/tests/test_skill_service.py apps/api/tests/roadmap/test_prompt_contracts.py
# All checks passed
```

No live provider or network calls were made; database-backed tests used only the
isolated `graphmind_codex_roadmap_test` database.

## QA example against the teaching principles

Representative scripted lesson excerpt (deterministic fixture text, not a live model
response):

> **Topic: Git branching**
>
> 1. **Simple useful model.** A branch is a movable label pointing at a commit;
>    making a branch lets you continue committing without moving the branch you
>    started from. This is a useful simplification: a branch is not a full copy of
>    the project, and it does not by itself isolate uncommitted work.
> 2. **First explained layer.** `HEAD` records which branch you are currently on.
>    When you commit, Git creates a commit from the current snapshot and moves the
>    current branch label forward to it. That is why switching branches changes
>    which label moves on your next commit.
> 3. **Second explained layer.** The commit graph can contain merges with two
>    parents. Keeping the earlier mental model, an example from step 1 evolves:
>    branch `feature` moves ahead of `main`, and merging records both tips as
>    parents so history no longer has to be linear. The label-only model still
>    describes how you create and move branches; it leaves out how reachability and
>    merges determine history.
> 4. **Check when useful.** Predict which branch label moves if you commit while on
>    `feature`; explain why. A correct answer demonstrates the label model, not
>    mastery of Git. You can mark the topic complete when you decide you are ready.

| Principle | Present |
| --- | --- |
| Simplest useful, accurate model first | Yes (step 1, with explicit limits) |
| One explained conceptual layer at a time | Yes (steps 2–3) |
| Why needed, how it works, how it connects | Yes (each layer) |
| Simplifications and limits named | Yes (step 1, step 3) |
| Adaptation to learner knowledge | Guidance requires it; deterministic excerpt assumes beginner and invites the learner to state prior knowledge |
| Continuity of one example or visual | Yes (`feature` commits evolved from step 1 to merge layer) |
| Lightweight check only when useful, no mastery claim | Yes (step 4; learner controls completion) |
| Correctness | Reviewed manually for Git semantics; no unsupported shortcuts |

## Limitations

- This is deterministic prompt/instruction and fixture evidence, not evaluation of a
  live provider. Actual model outputs may still deviate and would need live-provider
  sampling with configured credentials, which is out of scope for this issue.
- Topic lessons intentionally reject `MockProvider` with `MODEL_NOT_CONFIGURED`
  (`test_real_tutor_does_not_silently_use_mock_provider`); prompt-contract tests use
  scripted test providers and direct prompt-builder calls instead.
- No UI, API schema, migration, persisted session/revision, or provider-integration
  changes were made.
