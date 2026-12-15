# UX Navigation — Keyboard-First Navigation, Smart Prompting & Canvas View State

Date: 2026-12-15
Issue: BD-119
Branch: `agent/coder/bd-119` (targets `stage`; never targets `main`)
Starting commit: `8d61ad5aec5272c0e3ec5bcb90ae606b286d241e`
Stage merge: `origin/stage` was fetched before handoff and had advanced twice;
both updates were merged into this branch: BD-109 (`3c4215a`) and BD-114
(`fed8cf7`). Conflict resolutions preserved both sides in
`apps/api/src/main.py`, `apps/web/src/components/canvas/GraphCanvas.tsx`,
`apps/web/src/components/canvas/ThreadGraphNode.tsx`,
`apps/web/src/components/canvas/CanvasCard.tsx` and
`apps/web/src/components/chat/ChatContainer.tsx`. The additive canvas view-state
migration was re-chained after the stage head (`20261215_0011` code challenges)
as revision `20261215_0012` (down_revision `20261215_0011`); the existing
single-head assertions in `test_teach_back_migration.py` and
`test_challenge_migration.py` were updated to the new linear head.

## What changed

### Keyboard-first navigation and revision queue

- `apps/web/src/lib/shortcuts.ts` — shared shortcut catalog used by both the
  global hook and Settings.
- `apps/web/src/hooks/useKeyboardShortcuts.ts` — added Space (open prompt), Tab /
  Shift+Tab (cycle canvas node cards), Mod+Q (quick quiz), Mod+F (generate
  flashcards), Mod+R (revision queue), `/` (focus command-palette search), with
  editable/interactive target guards and conditional `preventDefault`; existing
  palette/sidebar/branch/Escape shortcuts remain unchanged.
- `apps/web/src/lib/chatTargets.ts` — selected-node and nearest-assistant target
  resolution shared by shortcuts and suggestions.
- `apps/web/src/components/chat/ChatContainer.tsx` — wired all new shortcuts,
  composer focus on chat/canvas (Space switches canvas selection to chat), Tab
  card traversal in graph DOM order, quick-quiz branch action, controlled
  `FlashcardModal` target, persisted `RevisionQueueDrawer` trigger, and `/`
  palette search focus; Escape closes queue/modal first.
- `apps/web/src/components/canvas/CommandPalette.tsx` — accepts an optional search
  input ref while preserving existing behavior.
- `apps/web/src/components/chat/ChatInput.tsx` — exposes imperative `focus()`.
- `apps/web/src/components/chat/RevisionQueueDrawer.tsx` — new shared-`Drawer`
  queue backed by persisted workspace flashcards with loading, empty, retryable
  error, answer reveal, previous/next, and source-node navigation.
- `apps/web/src/components/canvas/CanvasCard.tsx`,
  `apps/web/src/components/canvas/ThreadGraphNode.tsx` — canvas focus metadata
  (`data-canvas-node-card` / wrapper) used by Tab traversal.
- `apps/web/src/components/settings/SettingsPage.tsx` — Shortcuts tab now renders
  the real shared catalog.
- `apps/web/src/lib/flashcardApi.ts` — `listWorkspaceFlashcards`.
- `apps/api/src/routers/flashcards.py`,
  `apps/api/src/services/flashcard_service.py`, `apps/api/src/main.py` — read-only
  workspace-scoped `GET /api/v1/workspaces/{workspace_id}/flashcards` guarded by
  `require_workspace_read`.
- Tests: `apps/web/src/hooks/__tests__/useKeyboardShortcuts.test.tsx`,
  `apps/web/src/components/chat/__tests__/chat-shortcuts.test.tsx`,
  `apps/web/src/components/chat/__tests__/revision-queue.test.tsx`,
  `apps/web/src/components/settings/__tests__/shortcuts-settings.test.tsx`,
  `apps/web/src/lib/__tests__/flashcard-api.test.ts`,
  `apps/api/tests/test_flashcard_endpoints.py`.

### Smart context-aware prompt suggestions

- `apps/web/src/lib/promptSuggestions.ts` — pure `buildPromptSuggestions`
  derivation of 2–3 actionable chips from tree/active-node/assistant/sibling/
  branch-context/workspace state, returning none for empty chats, prompt-only
  trees, missing actionable nodes, or streaming.
- `apps/web/src/components/chat/ChatInput.tsx` — accessible suggestion chip group
  below the composer using shared `Button` primitives; hidden when streaming or
  unavailable.
- `apps/web/src/components/chat/ChatContainer.tsx` — suggestion memo and handlers
  executing the real quiz branch, summarize/follow-up branch, or flashcard modal.
- Tests: `apps/web/src/lib/__tests__/promptSuggestions.test.ts`,
  `apps/web/src/components/chat/__tests__/chat-input.test.tsx`,
  `apps/web/src/components/chat/__tests__/chat-shortcuts.test.tsx`.

### Canvas collapse, focus mode and smart minimap

- `apps/web/src/lib/canvas/graphViewState.ts` — pure `applyCollapse`,
  `focusBranchIds`, `minimapZone`, zone labels/colors.
- `apps/web/src/lib/canvas/types.ts`, `layoutState.ts`, `layoutPersistence.ts`,
  `spineLayout.ts`, `roadmapLayout.ts` — layout contract extended with
  `collapsedNodeIds`, `focusMode`, `focusNodeId`; signature includes view state;
  legacy server/cached layouts normalize safely; reconciliation retains hidden
  positions and view state.
- `apps/web/src/components/canvas/GraphCanvas.tsx`,
  `CanvasSurface.tsx`, `CanvasCard.tsx`, `ThreadGraphNode.tsx`,
  `MindMapEdge.tsx` — collapse/expand controls with `+N hidden` summary badge,
  persisted focus-mode toggle dimming non-branch cards/edges, mastery reload when
  minimap opens, smart minimap coloring and accessible legend, and preserved
  teach-back menu integration from `origin/stage`.
- `apps/web/src/app/globals.css` — semantic minimap zone tokens for light and
  dark themes.
- `apps/api/src/models/canvas.py`, `schemas/canvas.py`,
  `services/canvas_service.py` — additive columns/validation/read-write for view
  state.
- `apps/api/alembic/versions/20261215_0012_add_canvas_view_state.py` — additive
  idempotent/reversible migration chained after `20261215_0010`.
- Tests: `apps/web/src/lib/canvas/__tests__/graphViewState.test.ts`,
  `apps/web/src/lib/canvas/__tests__/layoutState.test.ts`,
  `apps/web/src/hooks/__tests__/useCanvasLayout.test.tsx`,
  `apps/web/src/components/canvas/__tests__/canvas-view-state.test.tsx`,
  `apps/api/tests/test_canvas_layout.py`,
  `apps/api/tests/test_canvas_view_state_migration.py`.

No shared status docs (`docs/ROADMAP.md`, `docs/PRD.md`,
`docs/integration/HANDOFF.md`, `docs/integration/LEARNING_STUDIO_BACKLOG.md`) were
edited. No external deployment, live provider/search calls, or secrets were used.

## Commands and results

Web typecheck:

```bash
cd apps/web && pnpm --filter @graphmind/web typecheck
# tsc --noEmit: passed
```

Web lint:

```bash
cd apps/web && pnpm --filter @graphmind/web lint
# passed with no errors; remaining warnings are pre-existing
# (GraphCanvas request-ref cleanup, MindMapEdge unused isStreaming,
# ChatContainer unused addNodeToWorkspace, FileLibraryView unused symbols,
# BranchPromotionModal resumeJobId dependency).
```

Web targeted + new suite:

```bash
cd apps/web && pnpm exec vitest run \
  src/components/canvas/__tests__ \
  src/components/chat/__tests__/chat-shortcuts.test.tsx \
  src/components/chat/__tests__/chat-input.test.tsx \
  src/components/chat/__tests__/revision-queue.test.tsx \
  src/components/settings/__tests__/shortcuts-settings.test.tsx \
  src/hooks/__tests__/useCanvasLayout.test.tsx \
  src/hooks/__tests__/useKeyboardShortcuts.test.tsx \
  src/lib/__tests__/flashcard-api.test.ts \
  src/lib/__tests__/promptSuggestions.test.ts \
  src/lib/canvas/__tests__ \
  src/components/challenges/__tests__ \
  src/components/chat/__tests__/code-challenge-node.test.tsx
# 23 test files passed; 114 tests passed
```

Existing chat-container suite (isolated after final stage merge):

```bash
cd apps/web && pnpm exec vitest run src/components/chat/__tests__/chat-container.test.tsx
# 24 tests passed
```

Web full suite:

```bash
cd apps/web && pnpm test
# Pre-merge run: 138 files passed, 756 tests passed.
# Post-merge runs: 138 files passed / 1 existing timing-sensitive test failed
# under host load (768 passed, 1 failed; failures differed between runs:
# PreferencesContext.test.tsx once, chat-container.test.tsx on later runs).
# Each failed file passed in isolation:
#   PreferencesContext.test.tsx: 3 passed
#   chat-container.test.tsx: 24 passed
```

Web production build:

```bash
pnpm --filter @graphmind/shared build && cd apps/web && pnpm build
# next build completed successfully (all routes generated/compiled)
```

Backend Alembic head check:

```bash
ENVIRONMENT=test DATABASE_URL="postgresql+asyncpg://balveerd@localhost:5432/graphmind_bd119_test" \
  /Users/balveerd/Projects/AI/GraphMind/.venv/bin/python -m alembic heads
# 20261215_0012 (head)
```

Backend targeted suites after final stage merge, fresh isolated database:

```bash
ENVIRONMENT=test DATABASE_URL="postgresql+asyncpg://balveerd@localhost:5432/graphmind_bd119_test" \
  /Users/balveerd/Projects/AI/GraphMind/.venv/bin/python -m pytest \
  apps/api/tests/test_canvas_layout.py \
  apps/api/tests/test_canvas_view_state_migration.py \
  apps/api/tests/test_flashcard_endpoints.py \
  apps/api/tests/test_challenge_migration.py \
  apps/api/tests/test_teach_back_migration.py -q
# 16 passed, 2 warnings in 50.02s
```

Backend full suite (run on a fresh isolated `graphmind_bd119_test` before the
`origin/stage` merges; post-merge targeted suites above cover the merged surface,
linear migration chain, and both stage migrations):

```bash
ENVIRONMENT=test DATABASE_URL="postgresql+asyncpg://balveerd@localhost:5432/graphmind_bd119_test" \
  /Users/balveerd/Projects/AI/GraphMind/.venv/bin/python -m pytest -q
# 726 passed, 8 warnings in 560.66s
```

Backend lint and typecheck:

```bash
/Users/balveerd/Projects/AI/GraphMind/.venv/bin/ruff check \
  apps/api/src apps/api/tests/test_canvas_layout.py \
  apps/api/tests/test_canvas_view_state_migration.py \
  apps/api/tests/test_flashcard_endpoints.py
# All checks passed

/Users/balveerd/Projects/AI/GraphMind/.venv/bin/python -m mypy apps/api/src
# 43 pre-existing errors in 15 untouched files; no errors in touched files
# (models/canvas.py, schemas/canvas.py, services/canvas_service.py,
# routers/flashcards.py, services/flashcard_service.py, main.py).
```

## Manual / acceptance verification notes

- Shortcut dispatch, modifier/plain-key input guards, and decline behavior are
  covered in `useKeyboardShortcuts.test.tsx`; integration behavior (Space focus
  and canvas-to-chat switch, `/` search focus, Mod+Q quiz, Mod+F flashcard target,
  Mod+R persisted queue, Tab/Shift+Tab canvas card traversal) is covered in
  `chat-shortcuts.test.tsx`.
- Suggestion chips are verified to derive from state, execute real branch/modal
  actions, and hide when streaming; pure tests cover empty/prompt-only/streaming,
  sibling comparison, and branch-context follow-ups.
- Collapse/expand restores hidden nodes, persists `collapsedNodeIds`, and shows
  `+N hidden`; focus mode dims non-branch cards/edges and persists
  `focusMode`/`focusNodeId`; minimap reloads mastery and exposes distinct
  mastered/explored/ghost colors plus an accessible legend.
- All persisted view-state round-trips, legacy defaults, invalid payload
  rejection, conflict behavior, and migration idempotency/reversibility are
  covered by API tests.

## Limitations

- Browser/OS-level quirks: `⌘Q` / `Ctrl+Q` may be reserved by the operating
  system or browser before page `keydown`; shortcuts call `preventDefault` only
  when an active, non-editable target handles them and never hijack typing in
  inputs, textareas, contenteditable regions, or (for Space/`/`) buttons.
- Revision queue intentionally lists all persisted workspace flashcards for
  review; FSRS due/overdue scheduling remains owned by BD-107/BD-116.
- Smart minimap mastery colors require mastery API data; items with no linked
  concepts or only stale/unexplored concepts are classified as the ghost zone.
  Minimap open state itself is local UI state; only collapse/focus graph view
  state is persisted.
- Tab graph-node traversal is scoped to canvas view and canvas node cards;
  toolbar/other controls retain native Tab behavior.
- Full web suite had intermittent failures in pre-existing timing-sensitive tests
  under concurrent host load as documented above; every failed test passed in
  isolation, and all feature test files passed.
