# Debate Mode + Weekly Knowledge Report — 2026-12-15

Issue: BD-123 (`[Phase7] Debate mode and weekly curator knowledge report`)
Branch: `agent/coder/bd-123` (targets `stage`, starting from `848ace941c7780c1f8564e9a40c09d07a29aeb75`)
Initial baseline `origin/stage`: `3c4215a`.
Review-round-1 merge: `origin/stage` `c64f7964c8c6e6843a7559d166472fa6c910bcbe`
merged in `6114b96265fbfd9bdeb72bb3d94e97b4747a8a0c`.
Review-round-2 final stage sync: `origin/stage`
`8e2335781c9430cea6799e5dad5211fe4664437` (BD-128, BD-124, BD-121, BD-111;
adds stage migrations `20261215_0015`, `20261215_0016`, `20261215_0017`)
merged in `fadea96`; the branch migration is re-chained to
`20261215_0018_bd123` after `20261215_0017`. Branch then differs from
`origin/stage` by the 29 feature files listed below.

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
  - `apps/api/alembic/versions/20261215_0018_bd123_debate_weekly_report.py` —
    additive, idempotent migration chained after `20261215_0017` (`stage` head)
    with unique revision id `20261215_0018_bd123` (shortened from the plan's
    40-char id so it fits the existing `alembic_version.version_num VARCHAR(32)`).
    Re-chained after each stage merge (original `20261215_0011_bd123`/`0010` →
    ... → `0015_bd123`/`0014` → final `0018_bd123`/`0017`).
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
    `apps/api/tests/test_study_planner_migration.py`,
    `apps/api/tests/test_challenge_migration.py`, and
    `apps/api/tests/test_social_learning_migration.py` after the stage
    merge/re-chain.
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
or network spend was used (scripted deterministic fake providers). All results
below are from the final re-chained branch head on `origin/stage` `8e233e5`
(merge commit `fadea96`, Alembic head `20261215_0018_bd123`).

Focused backend feature + migration/head tests:

```bash
ENVIRONMENT=test DATABASE_URL="postgresql+asyncpg://balveerd@localhost:5432/graphmind_codex_roadmap_test" \
  /Users/balveerd/Projects/AI/GraphMind/.venv/bin/python -m pytest \
  apps/api/tests/test_debate_service.py apps/api/tests/test_weekly_report_service.py \
  apps/api/tests/test_debate_weekly_report_migration.py apps/api/tests/test_teach_back_migration.py \
  apps/api/tests/test_study_planner_migration.py apps/api/tests/test_challenge_migration.py \
  apps/api/tests/test_social_learning_migration.py apps/api/tests/test_canvas_topology_key_migration.py -q
# 21 passed, 7 warnings (Starlette 422 deprecation warnings from existing style)
```

Backend regression (curator/mastery/next-topics/timeline-replay/flashcard-cascade/workspaces):

```bash
ENVIRONMENT=test DATABASE_URL="postgresql+asyncpg://balveerd@localhost:5432/graphmind_codex_roadmap_test" \
  /Users/balveerd/Projects/AI/GraphMind/.venv/bin/python -m pytest \
  apps/api/tests/test_curator_service.py apps/api/tests/test_mastery_service.py \
  apps/api/tests/test_next_topics.py apps/api/tests/test_timeline_replay.py \
  apps/api/tests/test_flashcard_cascade.py apps/api/tests/test_workspaces.py -q
# 21 passed
```

```bash
/Users/balveerd/Projects/AI/GraphMind/.venv/bin/ruff check apps/api/src \
  apps/api/tests/test_debate_service.py apps/api/tests/test_weekly_report_service.py \
  apps/api/tests/test_debate_weekly_report_migration.py \
  apps/api/alembic/versions/20261215_0018_bd123_debate_weekly_report.py \
  apps/api/tests/test_social_learning_migration.py apps/api/tests/test_challenge_migration.py \
  apps/api/tests/test_study_planner_migration.py apps/api/tests/test_teach_back_migration.py
# All checks passed!
```

```bash
DATABASE_URL="postgresql+asyncpg://balveerd@localhost:5432/graphmind_codex_roadmap_test" \
  /Users/balveerd/Projects/AI/GraphMind/.venv/bin/python -m alembic heads
# 20261215_0018_bd123 (head)
```

Frontend (worktree web package, dependencies installed offline from the local
pnpm store with `pnpm install --offline --frozen-lockfile`):

```bash
pnpm --filter @graphmind/web exec vitest run \
  src/components/chat/__tests__/debate-mode.test.tsx \
  src/components/curator/__tests__/weekly-knowledge-report.test.tsx \
  src/components/canvas/__tests__/canvas-interactions.test.tsx \
  src/components/canvas/__tests__/knowledge-signals-lsi042.test.tsx \
  src/components/chat/__tests__/learning-actions.test.tsx
# 5 test files passed, 35 tests passed

pnpm --filter @graphmind/web exec vitest run src/components/ui/__tests__/drawer.test.tsx
# 1 test file passed, 2 tests passed (shared Drawer Escape/dialog semantics)

pnpm --filter @graphmind/web typecheck   # tsc --noEmit passed
pnpm --filter @graphmind/web build       # Next.js production build succeeded (8 static pages)
```

Stage merge conflict resolution (round 2): kept both sides in
`apps/api/src/main.py` (`weekly_report` + stage `weekly_challenges`),
`apps/api/src/models/__init__.py` (debate/weekly-report exports + stage
social-learning exports), and set the head assertion in
`test_teach_back_migration.py`, `test_study_planner_migration.py`,
`test_challenge_migration.py`, and `test_social_learning_migration.py` to
`20261215_0018_bd123`; renamed/re-chained the migration to
`apps/api/alembic/versions/20261215_0018_bd123_debate_weekly_report.py`
(`revision = "20261215_0018_bd123"`, `down_revision = "20261215_0017"`,
chain length 18) and updated `test_debate_weekly_report_migration.py`
accordingly. The merge preserved stage-side `GraphCanvas.tsx`,
`ChatMessage.tsx`, and `packages/shared/src/index.ts` changes without conflict.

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
- **Light/dark + keyboard coverage note (DebateDrawer and
  WeeklyKnowledgeReportCard):** both components use shared primitives and
  semantic tokens only (`bg-surface`, `bg-background-secondary`,
  `text-foreground`, `text-foreground-muted`, `border-border`,
  `border-border-subtle`, `text-success`, etc.) with no hardcoded palette
  utilities, so they inherit the root `.dark` theme automatically; keyboard
  behavior relies on native labeled `button`/`textarea` controls, `aria-pressed`
  side-selection buttons, and the shared `Drawer` primitive (named dialog +
  Escape close, covered by `src/components/ui/__tests__/drawer.test.tsx`,
  2 passed). Both component test files run axe accessibility checks
  (`expectNoA11yViolations`) across their rendered states. No explicit
  dark-class snapshot test, Tab-order test, or real-browser light/dark visual
  walkthrough was added in this headless run; `next build`/`tsc` passed.
- Weekly report generation is on-demand/on-read and persisted per UTC week;
  no background cron/scheduler/email delivery was added, and generation does
  not call an LLM (deterministic graph/mastery derivation).
- Debate practice is deliberately not wired into mastery scoring, FSRS
  scheduling, or roadmap generation; closing a debate never claims mastery.
- Migration revision id is `20261215_0018_bd123` (re-chained after
  `20261215_0017` to stay single-head linear with stage) rather than the
  planned longer string because existing `alembic_version.version_num` is
  `VARCHAR(32)`; the migration remains additive. If stage advances with another
  migration before merge, the same re-chain is required.
