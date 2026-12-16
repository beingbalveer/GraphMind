# Debate Mode + Weekly Knowledge Report — 2026-12-15

Issue: BD-123 (`[Phase7] Debate mode and weekly curator knowledge report`)
Branch: `agent/coder/bd-123` (targets `stage`, starting from `848ace941c7780c1f8564e9a40c09d07a29aeb75`)
Initial baseline `origin/stage`: `3c4215a`.
Review-round-1 merge: `origin/stage` `c64f7964c8c6e6843a7559d166472fa6c910bcbe`
merged in `6114b96265fbfd9bdeb72bb3d94e97b4747a8a0c`.
Final stage sync: `origin/stage` `a57dc68060af6008ae0918d94d41faeebb9c40bb`
(BD-119, adds stage migration `20261215_0014`) merged in
`93a6c08`; branch then differs from `origin/stage` by the 29 feature files
listed below.

## What changed

- **Debate persistence + additive migration**
  - `apps/api/src/models/debate.py` — `debate_sessions` (`ds_…`,
    `active|summarized|exited`, locked `learner_side`, topic/viewpoint/opening
    snapshot, summary, `node_id` `SET NULL` so transcripts survive node
    deletion, workspace cascade) and `debate_turns` (`dt_…`, ordered unique
    `(session_id, turn_index)`, `learner|opponent|moderator`).
  - `apps/api/src/models/weekly_report.py` — `weekly_knowledge_reports`
    (`wkr_…`, unique `(workspace_id, week_start)`, `dismissed_at`, optional
    insight) and ordered `weekly_knowledge_report_items` (`wkri_…`,
    `knowledge_gap|connection_suggestion|shallow_exploration`, status
    `open|adopted|linked|explored`, payload/rationale/acted_at/action_result).
  - `apps/api/src/models/__init__.py` — exports the new models.
  - `apps/api/alembic/versions/20261215_0015_bd123_debate_weekly_report.py` —
    additive, idempotent migration chained after `20261215_0014` (`stage` head)
    with unique revision id `20261215_0015_bd123` (shortened from the plan's
    40-char id so it fits the existing `alembic_version.version_num VARCHAR(32)`).
    Re-chained after stage merges (original `20261215_0011_bd123`/`0010` →
    `0014`/`0013` → final `0015_bd123`/`0014`).
- **Debate API + service**
  - `apps/api/src/schemas/debate.py` — camelCase contracts, extra-forbid
    requests, node/topic exclusivity, bounded argument length and side enums.
  - `apps/api/src/services/debate_service.py` — server-configured provider
    resolution (no client keys/providers), strict opening JSON with tolerant
    fence/brace parsing, two opposing viewpoints + opening prompt, persisted
    multi-turn learner argument / opponent steelman + one rebuttal prompt,
    honest provider-assisted summary, provider-free exit, idempotent/safe
    closed-session handling, no persistence on provider/parse failure, clear
    503 when the server provider is unconfigured, progressive-teaching prompts
    (no winner/score/mastery claim; argumentation practice is not mastery) and
    fenced untrusted topic/transcript/argument boundaries.
  - `apps/api/src/routers/debate.py` — `/workspaces/{workspace_id}/debates`
    create/list(`?nodeId=`)/get, `/turns`, `/summarize`, `/exit` with workspace
    read/write RBAC and workspace-scoped lookups.
  - `apps/api/tests/test_debate_service.py` — lifecycle/resume/persistence,
    opening/side/turn/summarize/exit, provider/parse/empty-output failures with
    no partial rows, unconfigured-provider 503, prompt-boundary/progressive
    contract/no key leak, validation limits, editor/viewer/intruder and
    cross-workspace auth, node-delete `SET NULL` + workspace cascade.
- **Weekly Knowledge Report API + service**
  - `apps/api/src/schemas/weekly_report.py` — camelCase report/item/insight/
    action/dismiss contracts.
  - `apps/api/src/services/weekly_report_service.py` — deterministic UTC-week
    derivation from real graph/mastery state: `CuratorService.analyze_workspace_gaps`
    gaps, zero-incident-edge connection suggestions ranked by shared concept →
    matching domain concept/domain → embedding cosine when present → lexical
    overlap/recency, shallow/stale exploration detection from
    `MasteryService.get_workspace_mastery_summary`, and one insight linking two
    known concepts via `DOMAIN_CONCEPTS_CATALOG` prerequisite/domain relations
    (honest `null` with fewer than two known concepts). Idempotent persisted
    report per `(workspace_id, week_start)` with unique-constraint race
    rollback/re-read; dismiss and adopt-gap/create-link/explore actions are
    idempotent with persisted action results, workspace validation, viewer/
    member/non-member auth rules, connection edges with
    `relation_type="connection"` that never touch tree `parent_id`, and saved
    root explore nodes via `WorkspaceService.add_node_and_edge` with metadata
    source report/item.
  - `apps/api/src/routers/weekly_report.py` — `/workspaces/{workspace_id}/curator/reports/weekly`,
    `/{report_id}/dismiss`, `/{report_id}/items/{item_id}/actions` with read/
    write RBAC.
  - `apps/api/src/main.py` — registers both routers.
  - `apps/api/tests/test_weekly_report_service.py` — real graph/concept
    fixture generation (gap, connection, shallow/stale, two-concept insight),
    same-week idempotency/persisted actions, next-week new report, empty/single
    concept honest states, adopt/link/explore persisted effects and
    idempotency, dismiss persistence, concurrent GET race, viewer/editor/
    outsider auth, cross-workspace paths, workspace cascade.
  - `apps/api/tests/test_debate_weekly_report_migration.py` — single linear
    head/chain, idempotent upgrade/downgrade, table/column/constraint/FK
    delete-rule checks under a temporary schema; updated head expectations in
    `apps/api/tests/test_teach_back_migration.py`,
    `apps/api/tests/test_study_planner_migration.py`, and
    `apps/api/tests/test_challenge_migration.py` after the stage merge/re-chain.
- **Shared types + API clients**
  - `packages/shared/src/index.ts` — debate and weekly report TypeScript
    contracts.
  - `apps/web/src/lib/debateApi.ts` and
    `apps/web/src/lib/weeklyReportApi.ts` — `apiClient` wrappers with encoded
    IDs and abort-signal reads.
- **Accessible UI integration**
  - `apps/web/src/components/chat/DebateDrawer.tsx` — shared `Drawer`/
    `Button`/`Textarea`/`Badge`/`InlineFeedback`/`Skeleton`/`Surface`
    primitives and semantic tokens: session load/resume, two viewpoint cards,
    keyboard-accessible side selection, submit argument/rebuttal, persisted
    transcript, summarize/exit with retry states, honest provider errors, new
    debate/read-only states, explicit no-winner/no-mastery copy.
  - `apps/web/src/components/chat/ChatMessage.tsx` — "Debate this" action on
    assistant messages with a workspace, wired to `DebateDrawer`.
  - `apps/web/src/components/curator/WeeklyKnowledgeReportCard.tsx` —
    dismissible card/panel with week label, insight callout, grouped
    connection suggestions (Open node/Open match/Create link), shallow
    explorations (Explore/Open node), knowledge gaps (Adopt gap), persisted
    badges, loading/empty/error/retry states, aria-live feedback, canonical
    `@/lib/urls` navigation, `concept-mastery-updated` dispatch.
  - `apps/web/src/components/canvas/GraphCanvas.tsx` — mounts the card while
    undismissed and adds "Weekly report" to canvas actions to reopen dismissed
    reports.
  - `apps/web/src/components/chat/__tests__/debate-mode.test.tsx` — 7 UI tests
    (load retry/start/validation/turn/axe, resume/summarize/transcript/axe,
    exit, provider error retry/axe, summarize retry, read-only, ChatMessage
    trigger integration).
  - `apps/web/src/components/curator/__tests__/weekly-knowledge-report.test.tsx`
    — 6 UI tests (render/axe, canonical navigation, adopt/link/explore actions
    + mastery event, load/action retry + axe, dismiss/retry/hidden/reopen,
    empty/locked states + axe).
  - `apps/web/src/components/canvas/__tests__/canvas-interactions.test.tsx` and
    `.../knowledge-signals-lsi042.test.tsx` — mocks/coverage for the
    GraphCanvas-mounted card and actions-menu reopen.
- This evidence record.

No shared status files (`docs/ROADMAP.md`, `docs/PRD.md`,
`docs/integration/HANDOFF.md`, `docs/integration/LEARNING_STUDIO_BACKLOG.md`)
were edited.

## Commands and results

Backend tests used the existing repository virtualenv interpreter from the
worktree root and only isolated `*_test` databases; no live provider, search,
or network spend was used (scripted deterministic fake providers).

```bash
ENVIRONMENT=test DATABASE_URL="postgresql+asyncpg://balveerd@localhost:5432/graphmind_bd123_test" \
  /Users/balveerd/Projects/AI/GraphMind/.venv/bin/python -m pytest \
  apps/api/tests/test_debate_service.py apps/api/tests/test_weekly_report_service.py \
  apps/api/tests/test_debate_weekly_report_migration.py apps/api/tests/test_teach_back.py \
  apps/api/tests/test_teach_back_migration.py apps/api/tests/test_curator_service.py \
  apps/api/tests/test_mastery_service.py apps/api/tests/test_next_topics.py \
  apps/api/tests/test_timeline_replay.py apps/api/tests/test_flashcard_cascade.py \
  apps/api/tests/test_workspaces.py -q
# 39 passed, 5 warnings (Starlette 422 deprecation warnings from existing style)
```

After shortening the migration revision id to fit `VARCHAR(32)`:

```bash
ENVIRONMENT=test DATABASE_URL="postgresql+asyncpg://balveerd@localhost:5432/graphmind_bd123_test" \
  /Users/balveerd/Projects/AI/GraphMind/.venv/bin/python -m pytest \
  apps/api/tests/test_debate_weekly_report_migration.py apps/api/tests/test_teach_back_migration.py -q
# 4 passed
```

```bash
/Users/balveerd/Projects/AI/GraphMind/.venv/bin/ruff check apps/api/src \
  apps/api/tests/test_debate_service.py apps/api/tests/test_weekly_report_service.py \
  apps/api/tests/test_debate_weekly_report_migration.py apps/api/tests/test_teach_back_migration.py \
  apps/api/alembic/versions/20261215_0015_bd123_debate_weekly_report.py
# All checks passed!
```

Post-merge verification (final branch merges `origin/stage` `c64f796` and then
`a57dc68`; migration re-chained to `20261215_0015_bd123` after `20261215_0014`).
Conflicts resolved by keeping both sides' additions:
`apps/api/src/main.py` (stage `flashcards.workspace_router` + branch `debate`),
`apps/api/src/models/__init__.py`, `apps/web/src/components/canvas/GraphCanvas.tsx`
(stage minimap/focus-mode actions + branch weekly-report card/reopen action),
`apps/web/src/components/chat/ChatMessage.tsx` (stage challenge creation + branch
debate trigger), `packages/shared/src/index.ts` (stage active-learning/challenge
types + branch debate/report types), and head assertions in
`apps/api/tests/test_teach_back_migration.py`,
`apps/api/tests/test_study_planner_migration.py`, and
`apps/api/tests/test_challenge_migration.py` updated to `20261215_0015_bd123`.
Fresh isolated DB `graphmind_bd123_round3_test`:

```bash
ENVIRONMENT=test DATABASE_URL="postgresql+asyncpg://balveerd@localhost:5432/graphmind_bd123_round3_test" \
  /Users/balveerd/Projects/AI/GraphMind/.venv/bin/python -m pytest \
  apps/api/tests/test_debate_service.py apps/api/tests/test_weekly_report_service.py \
  apps/api/tests/test_debate_weekly_report_migration.py apps/api/tests/test_teach_back_migration.py \
  apps/api/tests/test_study_planner_migration.py apps/api/tests/test_challenge_migration.py \
  apps/api/tests/test_canvas_view_state_migration.py -q
# 20 passed, 6 warnings

ENVIRONMENT=test DATABASE_URL="postgresql+asyncpg://balveerd@localhost:5432/graphmind_bd123_round3_test" \
  /Users/balveerd/Projects/AI/GraphMind/.venv/bin/python -m pytest \
  apps/api/tests/test_curator_service.py apps/api/tests/test_mastery_service.py \
  apps/api/tests/test_next_topics.py apps/api/tests/test_timeline_replay.py \
  apps/api/tests/test_flashcard_cascade.py apps/api/tests/test_workspaces.py -q
# 21 passed

/Users/balveerd/Projects/AI/GraphMind/.venv/bin/ruff check apps/api/src \
  apps/api/tests/test_debate_service.py apps/api/tests/test_weekly_report_service.py \
  apps/api/tests/test_debate_weekly_report_migration.py apps/api/tests/test_teach_back_migration.py \
  apps/api/tests/test_study_planner_migration.py apps/api/tests/test_challenge_migration.py \
  apps/api/alembic/versions/20261215_0015_bd123_debate_weekly_report.py
# All checks passed!

pnpm --filter @graphmind/web exec vitest run \
  src/components/chat/__tests__/debate-mode.test.tsx \
  src/components/curator/__tests__/weekly-knowledge-report.test.tsx \
  src/components/canvas/__tests__/canvas-interactions.test.tsx \
  src/components/canvas/__tests__/knowledge-signals-lsi042.test.tsx \
  src/components/chat/__tests__/learning-actions.test.tsx
# 5 test files passed, 35 tests passed

pnpm --filter @graphmind/web typecheck   # passed
pnpm --filter @graphmind/web lint        # no errors (pre-existing warnings only)
pnpm --filter @graphmind/web build       # succeeded
```

Migration round-trip on isolated `graphmind_bd123_round3_mig` (metadata
bootstrapped at `20261215_0014` with the four owned tables removed;
`upgrade head` → `downgrade -1` → `upgrade head`):

```bash
DATABASE_URL="postgresql+asyncpg://balveerd@localhost:5432/graphmind_bd123_round3_mig" \
  /Users/balveerd/Projects/AI/GraphMind/.venv/bin/python -m alembic -c alembic.ini upgrade head
# upgrade 20261215_0014 -> 20261215_0015_bd123
DATABASE_URL="postgresql+asyncpg://balveerd@localhost:5432/graphmind_bd123_round3_mig" \
  /Users/balveerd/Projects/AI/GraphMind/.venv/bin/python -m alembic -c alembic.ini downgrade -1
# downgrade 20261215_0015_bd123 -> 20261215_0014
DATABASE_URL="postgresql+asyncpg://balveerd@localhost:5432/graphmind_bd123_round3_mig" \
  /Users/balveerd/Projects/AI/GraphMind/.venv/bin/python -m alembic -c alembic.ini upgrade head
# upgrade 20261215_0014 -> 20261215_0015_bd123
DATABASE_URL="postgresql+asyncpg://balveerd@localhost:5432/graphmind_bd123_round3_mig" \
  /Users/balveerd/Projects/AI/GraphMind/.venv/bin/python -m alembic -c alembic.ini heads
# 20261215_0015_bd123 (head)
```

Frontend (worktree web package, `node_modules` installed from the existing
offline pnpm store):

```bash
pnpm --filter @graphmind/web exec vitest run \
  src/components/chat/__tests__/debate-mode.test.tsx \
  src/components/curator/__tests__/weekly-knowledge-report.test.tsx
# 2 test files passed, 13 tests passed
```

```bash
pnpm --filter @graphmind/web exec vitest run \
  src/components/canvas/__tests__/canvas-interactions.test.tsx \
  src/components/canvas/__tests__/knowledge-signals-lsi042.test.tsx \
  src/components/chat/__tests__/learning-actions.test.tsx
# 3 test files passed, 22 tests passed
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

Full web regression:

```bash
pnpm --filter @graphmind/web test
# 133 test files passed, 747 tests passed; 1 unrelated timing failure:
# src/context/__tests__/PreferencesContext.test.tsx (passes in isolation: 3 passed).
# An earlier full run had a different unrelated timing failure in
# src/components/roadmap/__tests__/revision-history.test.tsx (passes in isolation: 2 passed).
```

## Covered behavior

- Debate sessions persist two opposing viewpoints/opening prompt, lock the
  learner's chosen side on the first turn, persist alternating learner and
  steelman opponent turns across reloads, summarize honestly or exit without
  a provider call, refuse turns after close, and keep transcripts when the
  source node is deleted.
- Provider failures/parse errors/empty output return retryable 502 and leave
  no half-created session or duplicate turns; an unconfigured server provider
  returns a clear retryable 503 rather than generic mock text; API keys are
  never accepted from clients, returned, stored, or included in prompts.
- Prompts include progressive-teaching/no-winner/no-mastery rules and fence
  node content, transcript, and learner arguments as untrusted data.
- Weekly reports are derived deterministically from real workspace nodes,
  edges, concepts and mastery state, persist exactly one report per workspace
  UTC week (concurrent GET safe), preserve action/dismiss state on re-read,
  create a new report next week, and return an honest empty report when there
  is insufficient state.
- Weekly actions have persisted effects: gap adoption creates/reuses the
  curator concept; link creation persists a `connection` edge without mutating
  tree parents; explore resolves an existing linked node/root chat or creates
  and links one saved root exploration node; repeated actions are idempotent;
  viewers can read but not mutate, non-members get 404, and workspace deletion
  cascades reports/items.
- UI flows are keyboard/axe-tested, use shared primitives/semantic tokens,
  show honest loading/error/retry/empty/read-only states, and navigate with
  canonical URL helpers.

## Limitations

- All provider flows in automated tests are deterministic scripted mocks; no
  live provider evaluation, external deployment, search spend, or network
  calls were performed.
- Manual visual light/dark and real-browser keyboard walkthroughs were not
  performed in this headless run; accessibility is covered by role/label
  assertions and axe checks via the existing `expectNoA11yViolations` gate,
  and `next build`/`next lint`/`tsc` passed.
- Weekly report generation is on-demand/on-read and persisted per UTC week;
  no background cron/scheduler/email delivery was added, and generation does
  not call an LLM (deterministic graph/mastery derivation).
- Debate practice is deliberately not wired into mastery scoring, FSRS
  scheduling, or roadmap generation; closing a debate never claims mastery.
- Migration revision id is `20261215_0015_bd123` (re-chained after
  `20261215_0014` to stay single-head linear with stage) rather than the
  planned longer string because existing `alembic_version.version_num` is
  `VARCHAR(32)`; the migration remains additive.
