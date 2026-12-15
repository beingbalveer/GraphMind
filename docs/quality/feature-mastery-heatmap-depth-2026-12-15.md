# Mastery Heatmap, Dynamic Gap Analysis & Exploration Depth — 2026-12-15

Branch: `agent/coder/bd-110` (targets `stage`). Issue: BD-110.

## Review follow-up (merged `stage` + deep-thread fix)

- Merged current `origin/stage` (final merged base `6178ae9`, including
  BD-109/BD-112/BD-113/BD-114/BD-116) into `agent/coder/bd-110` and resolved
  content conflicts in `CanvasCard.tsx`, `GraphCanvas.tsx`, and
  `ThreadGraphNode.tsx` by keeping all feature sets: challenge-card
  styling/labels, teach-back actions/modal, smart-discovery ghost
  suggestions/enrich action, and the mastery heatmap + depth indicators.
  BD-113 active-learning changes, `globals.css`, `ChatContainer.tsx`, and
  `packages/shared/src/index.ts` auto-merged cleanly.
- Replaced the recursive `_subtree_branch_counts` traversal with an iterative
  post-order stack plus a visited/cycle guard, preserving branch-edge counting
  semantics. Added `test_build_workspace_heatmap_handles_deep_thread_chain`
  covering a 1,200-node chain through `build_workspace_heatmap_entries`.
- Stabilized a full-suite timing race in the merged `code-challenge-node` test
  by waiting for loaded challenge content instead of only the loading card.
- Merged-base verification (`6178ae9`): full backend suite **714 passed**; full
  web suite **144 files / 784 tests passed**; typecheck, shared build, lint
  (pre-existing warnings only), and ruff passed.

## Implemented

### Persisted heatmap + depth aggregation
- Added read-scoped `GET /workspaces/{workspace_id}/mastery/heatmap`
  (`apps/api/src/routers/mastery.py`) backed by
  `MasteryService.get_workspace_heatmap` and a shared pure aggregator
  `build_workspace_heatmap_entries` (`apps/api/src/services/mastery_service.py`).
- Each persisted node entry is derived deterministically from:
  - **Questions asked**: user-role messages in the node's ancestor lineage.
  - **Branches**: distinct child branch edges inside the node's descendant subtree.
  - **Quiz signals**: linked concepts' `times_quizzed`, `times_correct`,
    `confidence_score`, `mastery_level`, and staleness (`last_reviewed_at`).
  - **Optional spaced repetition**: `concept.metadata.spacedRepetition`
    (`passed`, `lastRating`, `reviewedAt`); absent/malformed metadata degrades
    safely to no SR signal. No migration was needed.
  - **Recency**: time since last node/concept/review interaction (fresh ≤3 days,
    recent ≤14 days, stale >14 days).
- Heat score (0–1) combines questions 45%, branches 10%, mastery 15%, quiz
  accuracy 20%, optional SR 10%, multiplied by a recency factor (1.0 / 0.9 /
  0.6; 0.85 when no timestamp). So a node with 5 questions, 2 branches, a mastered
  concept, perfect quiz, and passed SR is hot; a node with one question and no
  concepts is cold.
- Temperature thresholds: **Cold < 0.25**, **Cool < 0.50**, **Warm < 0.70**,
  **Hot ≥ 0.70**.
- Depth thresholds (FEATURE_RESEARCH §4.3): **Surface** (1–2 questions),
  **Moderate** (3–5 questions or 1–2 branches), **Deep** (5+ questions, 3+
  branches, or quiz completed), **Mastered** (deep + spaced repetition passed).
- Response includes the workspace-level `nodes` map (every node ID) plus a
  `legend`/threshold metadata block for deterministic UI/accessibility.
- Unknown workspaces return `404`; missing concepts/nodes degrade to
  `cold`/`surface`.

### Gap analysis prioritization
- Extended `KnowledgeGap` (`apps/api/src/schemas/curator.py`) with
  `explorationDepth`, `priorityScore`, `priorityRank`, and `priorityFactors`
  while preserving existing fields and statuses.
- `CuratorService.analyze_workspace_gaps` now reuses the same node heatmap/depth
  aggregation to label prerequisite exploration depth and ranks gaps by a
  composite deterministic score: severity + dependent impact + status weakness
  (`weak_retention`/`stale`/`unexplored` ahead of merely `missing`) + shallow
  depth + foundational importance + low-confidence/staleness hints. Existing
  `/curator/gaps` and adoption endpoints remain response-compatible.

### Shared types & client
- `packages/shared/src/index.ts`: added heatmap/depth/legend/entry types and
  extended `KnowledgeGap` with optional priority/depth fields.
- `apps/web/src/lib/workspaceApi.ts`: added `getWorkspaceMasteryHeatmap`.

### Canvas heatmap UI
- `apps/web/src/components/canvas/GraphCanvas.tsx`:
  - Visible **Mastery heatmap** toggle button with `aria-pressed` next to the
    canvas controls (existing canvas options menu item retained).
  - Fetches `/mastery/heatmap` when enabled, refreshes on
    `concept-mastery-updated`, and reports load failures honestly.
  - Compact legend with text labels + shape cues (not color alone) for
    Cold/Cool/Warm/Hot and explicit descriptions, working in light/dark themes.
- `apps/web/src/components/canvas/CanvasCard.tsx`,
  `ThreadGraphNode.tsx`, `masteryHeatmap.ts`:
  - Heat styling uses semantic CSS tokens `--heat-*` (light + dark defined in
    `apps/web/src/app/globals.css`), preserving selection borders and existing
    concept mastery badges.
  - Subtle accessible depth indicator per node (icon + label; depth description
    and heat rationale exposed through accessible description/title/sr-only).
  - Transitions are `motion-reduce`-safe (existing global reduced-motion rules
    also neutralize motion).
  - Resolves a projected canvas segment to its strongest persisted
    lineage/thread entry.

### Prioritized actionable focus areas
- `apps/web/src/components/canvas/KnowledgeSignalsPanel.tsx`:
  - Gaps list shows priority rank (`#1`…), depth badge (`Surface depth`, etc.),
    and priority factors so shallow/weak prerequisites surface first.
  - Kept **Adopt gap** and added **Start exploring**, wired through an
    `onStartTopic` callback (GraphCanvas → ChatContainer switches to chat and
    sends the focused prompt). Reports send rejection and unavailable-chat
    states honestly; no dead button.
- `apps/web/src/components/chat/ChatContainer.tsx`: passes the real chat-send
  handler to GraphCanvas for the Start exploring action.

## Changed files

- `apps/api/src/schemas/mastery.py`
- `apps/api/src/schemas/curator.py`
- `apps/api/src/services/mastery_service.py`
- `apps/api/src/services/curator_service.py`
- `apps/api/src/routers/mastery.py`
- `apps/api/tests/test_mastery_heatmap.py` (new)
- `apps/api/tests/test_curator_service.py`
- `packages/shared/src/index.ts`
- `apps/web/src/lib/workspaceApi.ts`
- `apps/web/src/app/globals.css`
- `apps/web/src/components/canvas/masteryHeatmap.ts` (new)
- `apps/web/src/components/canvas/GraphCanvas.tsx`
- `apps/web/src/components/canvas/CanvasCard.tsx`
- `apps/web/src/components/canvas/ThreadGraphNode.tsx`
- `apps/web/src/components/canvas/KnowledgeSignalsPanel.tsx`
- `apps/web/src/components/chat/ChatContainer.tsx`
- `apps/web/src/components/canvas/__tests__/mastery-heatmap-depth.test.tsx` (new)
- `apps/web/src/components/chat/__tests__/code-challenge-node.test.tsx` (merged timing-race stabilization)
- `docs/quality/feature-mastery-heatmap-depth-2026-12-15.md` (new)

No shared status files (`docs/ROADMAP.md`, `docs/PRD.md`,
`docs/integration/HANDOFF.md`, `docs/integration/LEARNING_STUDIO_BACKLOG.md`)
were edited. No database migration was added.

## Tests added

- `apps/api/tests/test_mastery_heatmap.py` — cold/surface defaults and legend
  metadata, all four temperatures and depth thresholds (cold/cool/warm/hot;
  surface/moderate/deep/mastered), optional SR metadata upgrade without SR,
  missing-workspace 404, pure depth/recency/SR helper assertions, and a
  1,200-node deep-thread chain aggregation regression (no recursion error).
- `apps/api/tests/test_curator_service.py` — shallow/weak gap ranks ahead of a
  merely missing gap with comparable impact; shared node depth aggregation
  labels a multi-question prerequisite as moderate.
- `apps/web/src/components/canvas/__tests__/mastery-heatmap-depth.test.tsx` —
  visible toggle (`aria-pressed`), legend text/shape cues, persisted heat/depth
  rendering per node, refresh on `concept-mastery-updated`, toggle-off, honest
  load failure, prioritized gap ordering/rank/depth badges, Start exploring
  wiring/failure/unavailable-chat handling, GraphCanvas integration, and
  primitive/semantic-token source checks.

## Commands and results

Backend tests used the isolated `graphmind_heatmap_test` database only; no
live providers or external network calls were made.

```bash
ENVIRONMENT=test DATABASE_URL="postgresql+asyncpg://balveerd@localhost:5432/graphmind_heatmap_test" \
  /Users/balveerd/Projects/AI/GraphMind/.venv/bin/python -m pytest \
  apps/api/tests/test_mastery_heatmap.py apps/api/tests/test_mastery_service.py \
  apps/api/tests/test_curator_service.py apps/api/tests/test_next_topics.py -q
# 17 passed (includes deep-thread chain regression)
```

```bash
ENVIRONMENT=test DATABASE_URL="postgresql+asyncpg://balveerd@localhost:5432/graphmind_heatmap_test" \
  /Users/balveerd/Projects/AI/GraphMind/.venv/bin/python -m pytest \
  apps/api/tests/test_mastery_heatmap.py apps/api/tests/test_mastery_service.py \
  apps/api/tests/test_curator_service.py apps/api/tests/test_next_topics.py \
  apps/api/tests/test_timeline_replay.py apps/api/tests/test_workspace_rbac.py -q
# 24 passed (pre-merge base)
```

```bash
ENVIRONMENT=test DATABASE_URL="postgresql+asyncpg://balveerd@localhost:5432/graphmind_heatmap_test" \
  /Users/balveerd/Projects/AI/GraphMind/.venv/bin/python -m pytest apps/api/tests -q
# 714 passed (merged branch 6178ae9, 13 existing warnings)
```

```bash
/Users/balveerd/Projects/AI/GraphMind/.venv/bin/ruff check apps/api/src \
  apps/api/tests/test_mastery_heatmap.py apps/api/tests/test_curator_service.py
# All checks passed (re-run on merged branch)
```

```bash
pnpm --filter @graphmind/web exec vitest run \
  src/components/canvas/__tests__/mastery-heatmap-depth.test.tsx \
  src/components/canvas/__tests__/knowledge-signals-lsi042.test.tsx \
  src/components/canvas/__tests__/canvas-interactions.test.tsx \
  src/components/chat/__tests__/cross-surface-learning.test.tsx \
  src/components/canvas/__tests__/canvas-card.test.tsx \
  src/components/canvas/__tests__/knowledge-canvas.test.tsx
# 6 files passed, 28 tests passed
```

```bash
pnpm --filter @graphmind/web exec vitest run \
  src/components/canvas/__tests__/mastery-heatmap-depth.test.tsx \
  src/components/canvas/__tests__/smart-discovery.test.tsx \
  src/components/canvas/__tests__/knowledge-signals-lsi042.test.tsx \
  src/components/canvas/__tests__/canvas-interactions.test.tsx \
  src/components/canvas/__tests__/canvas-card.test.tsx \
  src/components/chat/__tests__/cross-surface-learning.test.tsx
# 6 files passed, 35 tests passed (merged branch)
```

```bash
pnpm --filter @graphmind/web test
# 144 files passed, 784 tests passed (merged branch, incl. BD-112/BD-113/BD-114/BD-116)
```

```bash
pnpm --filter @graphmind/web typecheck
# tsc --noEmit passed
```

```bash
pnpm --filter @graphmind/shared build
# tsc passed
```

```bash
pnpm --filter @graphmind/web lint
# next lint exited successfully with pre-existing warnings only
```

## Manual / deterministic verification

- Verified in component tests that toggling **Mastery heatmap** changes node
  rendering (`data-heat-temperature`, depth indicator, heat card classes) only
  after persisted `/mastery/heatmap` data loads, and that the legend uses both
  text (`Cold/Cool/Warm/Hot`, `Unexplored/Familiar/Practiced/Mastered`) and
  shape cues.
- Verified the canvas toggle refreshes after `concept-mastery-updated`, toggles
  off cleanly, and surfaces a real alert on load failure.
- Verified prioritized gaps render rank, depth badge, and weakness factors from
  persisted curator output; **Start exploring** sends a focused prompt through
  the host callback and shows honest errors when chat is unavailable or sending
  fails.
- Verified light/dark heat tokens are defined in semantic CSS variables and
  transitions respect reduced-motion preferences via global and component-level
  `motion-reduce` rules.
- No browser session was run (local-only deterministic API/component evidence).

## Limitations

- Spaced repetition is read from optional concept metadata
  (`metadata.spacedRepetition`) because this repo has no full FSRS scheduler
  table yet; nodes with no SR metadata correctly classify as deep (not mastered)
  unless SR is explicitly recorded.
- Heat/depth aggregates per persisted node lineage and subtree; the canvas
  projects a segment to the strongest entry among its message IDs/thread root.
- The heatmap overlay is a conversation-canvas overlay; chat-view messages show
  no separate heat tint. The persisted chat messages feed the same workspace
  heatmap/depth aggregation.
- Gap priority is deterministic heuristics over the existing domain ontology,
  not a live LLM judgment; it preserves existing gap fields/statuses for
  compatibility.
