# Real-Time Multiplayer Collaboration (Enterprise §3.1) — 2026-12-15

Issue: BD-125. Branch: `agent/coder/bd-125` (targets `stage`).

## What changed

### Backend
- `apps/api/src/services/collab_crdt.py` — deterministic op-based LWW-register
  CRDT with Lamport clocks, canonical `(clock, actorId, opId)` tie-break,
  delete tombstones, idempotent op dedupe, and canonical JSON serialization.
- `apps/api/src/models/collaboration.py` — `collab_documents` (compacted per-room
  snapshot), `collab_ops` (deduped persistent op log), `branch_merge_resolutions`
  (canonical sibling order + provenance).
- `apps/api/alembic/versions/20261215_0011_add_collaboration.py` — additive,
  linear migration chained after the latest stage head `20261215_0010` (single Alembic head).
- `apps/api/src/services/collab_service.py` — room-scoped persistence, server
  side actor attribution, validation/size limits, idempotent op application,
  safe compaction, workspace role authorization, chat-root validation.
- `apps/api/src/services/collab_hub.py` — in-process room hub with connection
  limits, join/update/leave broadcasts, heartbeat TTL sweep, graceful and abrupt
  disconnect cleanup, and per-connection send serialization.
- `apps/api/src/routers/collaboration.py` — feature-gated
  `GET /api/v1/workspaces/{ws}/chats/{chat}/collaboration` snapshot endpoint and
  authenticated `WS /api/v1/workspaces/{ws}/chats/{chat}/collaboration/ws`
  endpoint (cookie/Bearer/query token auth, RBAC enforcement, viewer read-only
  subscription, presence messages, op size/frame/rate limits).
- `apps/api/src/services/branch_merge.py` —
  deterministic sibling branch ordering by `(clock, actorId, opId)`,
  same-node conflict resolution with deterministic winner and retained losing
  variants (`metadata.branchMerge.mergedFrom`), `branchMerge` provenance
  metadata, idempotent retries, and persisted resolution rows.
- `apps/api/src/services/workspace_service.py` — integrates deterministic branch
  merge only when optional collaboration attribution is provided; single-user
  node creation keeps its existing response/metadata shape. Graph snapshot and
  chat list order collaborative siblings deterministically.
- `apps/api/src/schemas/workspace.py` — optional `collaboration` attribution on
  node create.
- `apps/api/src/config.py`, `.env.example` — `COLLABORATION_ENABLED` (default off)
  plus presence TTL/heartbeat, op/frame/rate/connection limits and op-log
  compaction settings; `NEXT_PUBLIC_COLLABORATION_ENABLED` documented.
- `apps/api/src/models/__init__.py`, `apps/api/src/main.py` — model registration
  and router wiring.

### Frontend
- `apps/web/src/lib/collaboration/crdt.ts` — TypeScript CRDT implementation
  matching Python canonical vectors byte-for-byte.
- `apps/web/src/lib/collaboration/collabApi.ts` — flag check, snapshot fetch and
  REST/WebSocket URL helpers.
- `apps/web/src/hooks/useCollaboration.ts` — feature-flagged WebSocket
  connection, snapshot sync, local layout op publication, remote op application,
  reconnect with bounded exponential backoff + resync, presence
  cursor/typing/focus publishing (throttled cursors), heartbeat pings, stale
  peer cleanup, and graceful fallback state.
- `apps/web/src/components/canvas/PresenceLayer.tsx` — remote cursors with user
  labels, typing indicators, inline chat presence, semantic tokens, accessible
  labels, hidden when no collaborators / flag off.
- `apps/web/src/components/canvas/CanvasSurface.tsx` — presence overlay,
  canvas pointer flow-coordinate publishing, node avatar badges.
- `apps/web/src/components/canvas/GraphCanvas.tsx` — wires collaboration layout
  transport and node focus presence.
- `apps/web/src/lib/canvas/layoutPersistence.ts` — optional collaboration
  transport; connected transport publishes local moves, remote layouts apply
  into the store, and disconnect/unavailable socket falls back to the existing
  REST revision PUT path.
- `apps/web/src/components/chat/ChatInput.tsx` — optional typing presence hook.
- `apps/web/src/components/chat/ChatContainer.tsx` — presence WS for chat view,
  inline typing/peer presence, active-node focus presence, and optional
  collaboration attribution on persisted chat nodes when connected.
- `apps/web/src/lib/workspaceApi.ts` — passes optional collaboration attribution
  fields on node persistence.

### Tests / fixtures
- `apps/api/tests/fixtures/collab_crdt_vectors.json` — shared Python/TS canonical
  convergence vectors.
- `apps/api/tests/test_collab_crdt.py` — permutations, dedupe, tie-break,
  tombstones, validation.
- `apps/api/tests/test_collab_sync.py` — feature flag gating, membership/root
  isolation, concurrent persistence convergence + dedupe, authenticated
  WebSocket sync, server-derived actor identity, viewer read-only, presence
  join/update/leave cleanup, reconnect/resync, cross-workspace isolation, TTL
  expiry, message/op/frame validation limits.
- `apps/api/tests/test_branch_merge.py` — arrival-order-independent branch
  ordering and resolution rows, deterministic conflict winner + retained loser
  provenance, idempotent retries, single-user metadata compatibility.
- `apps/web/src/lib/collaboration/__tests__/crdt.test.ts` — shared vector parity
  with Python, dedupe, tie-break/tombstones, invalid ops.
- `apps/web/src/hooks/__tests__/useCollaboration.test.tsx` — flag-off inertness,
  snapshot/local op/presence/reconnect resync, socket failure backoff, presence
  sending.
- `apps/web/src/lib/collaboration/__tests__/layoutTransport.test.ts` — connected
  transport routing + REST fallback on disconnect, remote layout application.
- `apps/web/src/components/canvas/__tests__/canvas-presence.test.tsx` — cursors,
  typing indicators, inline presence, node avatars, empty/disabled hidden state.

## Commands and results

The worktree had no installed `node_modules`; frontend checks used temporary
gitignored symlinks to the repository's existing pnpm toolchain, with Vitest
resolving worktree sources through the local tsconfig alias. Backend checks used
the repository virtualenv from the worktree root (so `pythonpath` resolved
worktree sources) and isolated `*_test` databases.

```bash
ENVIRONMENT=test DATABASE_URL="postgresql+asyncpg://balveerd@localhost:5432/graphmind_codex_roadmap_test" \
  /Users/balveerd/Projects/AI/GraphMind/.venv/bin/python -m pytest \
  apps/api/tests/test_collab_crdt.py apps/api/tests/test_collab_sync.py \
  apps/api/tests/test_branch_merge.py apps/api/tests/test_canvas_layout.py \
  apps/api/tests/test_workspaces.py apps/api/tests/test_workspace_rbac.py \
  apps/api/tests/test_branch_integrity.py -q
# 39 passed (7 pre-existing Starlette deprecation warnings) in 138.92s
```

```bash
ENVIRONMENT=test DATABASE_URL="postgresql+asyncpg://balveerd@localhost:5432/graphmind_bd125_test" \
  /Users/balveerd/Projects/AI/GraphMind/.venv/bin/python -m pytest apps/api/tests -q
# 665 passed, 8 warnings in 846.38s (0:14:06)
```
(The full run used a fresh isolated `graphmind_bd125_test` database to avoid
cross-process interference on the shared local test database.)

Before handoff, `origin/stage` had advanced with BD-109 (teach-back mode). It was
merged into the task branch; the collaboration migration was re-chained as
`20261215_0011` after BD-109's `20261215_0010` to keep one linear Alembic head,
and the stage migration test's head assertion was updated accordingly. Post-merge
targeted verification passed: collaboration + canvas/layout/workspace/RBAC/
branch-integrity + teach-back backend suites (`47 passed`) and frontend
collaboration + canvas suites (`27 passed`), plus `tsc --noEmit`.

```bash
/Users/balveerd/Projects/AI/GraphMind/.venv/bin/ruff check <changed backend files>
# All checks passed!
```
Repo-wide `ruff check apps/api/src apps/api/tests apps/api/alembic/versions`
additionally reports pre-existing import/unused issues in untouched baseline
files (`apps/api/tests/test_branch_integrity.py`,
`apps/api/tests/test_standalone_chat.py`).

```bash
ENVIRONMENT=test PYTHONPATH=apps/api/src:packages/ai-core/src \
  /Users/balveerd/Projects/AI/GraphMind/.venv/bin/python -m alembic heads
# 20261215_0011 (head)
```
Migration round-trip against `graphmind_bd125_migration_test` (phase-4 base
schema seeded): `alembic upgrade head` created
`collab_documents`, `collab_ops`, `branch_merge_resolutions`; downgrade to the
previous revision then `alembic upgrade head` completed cleanly. After merging
`origin/stage` (BD-109 teach-back migration), the collaboration migration was
re-chained to revision `20261215_0011` with `down_revision = 20261215_0010`.

```bash
pnpm --filter @graphmind/web exec vitest run \
  src/lib/collaboration/__tests__/crdt.test.ts \
  src/hooks/__tests__/useCollaboration.test.tsx \
  src/components/canvas/__tests__/canvas-presence.test.tsx \
  src/lib/collaboration/__tests__/layoutTransport.test.ts
# 18 passed (4 files)
```

```bash
pnpm --filter @graphmind/web test
# 135 files passed, 740 tests passed in 300.82s
```
After the final presence-only hook cleanup (`syncLayout: false`), the
collaboration-focused suite (`crdt.test.ts`, `useCollaboration.test.tsx`,
`layoutTransport.test.ts`, `canvas-presence.test.tsx`) passed 18/18 and a full
rerun passed 739/740; the single failure was the unrelated, pre-existing
`PreferencesContext.test.tsx` theme-class assertion, which passed 3/3 in
isolation. Two timing-sensitive pre-existing `chat-container.test.tsx` cases
also passed individually during targeted re-runs; the full suite above passed
all 24 at baseline verification.

```bash
pnpm --filter @graphmind/web typecheck
# tsc --noEmit: passed
pnpm --filter @graphmind/web build
# Next.js 15.1.7 production build succeeded
```

## Limitations

- The WebSocket hub is intentionally in-process (single API process). Multi-node
  pub/sub / Redis / horizontal WebSocket scaling is out of scope per the issue
  plan; reconnect/resync gracefully recovers per-process state.
- Offline-first local CRDT persistence is not added; when the socket or flag is
  unavailable, the existing local draft + REST canvas layout revision path
  remains the fallback.
- Presence is ephemeral and not persisted; it only reflects live room
  connections.
- No live provider/search or external deployment calls were made.
- Real two-browser manual presence testing was not performed here; deterministic
  WebSocket integration tests (TestClient with real DB/auth/rooms) and React
  hook/UI tests cover sync, presence, isolation, cleanup, and fallback behavior.
- Shared status documents (`docs/ROADMAP.md`, `docs/PRD.md`,
  `docs/integration/HANDOFF.md`, `docs/integration/LEARNING_STUDIO_BACKLOG.md`)
  were not edited; final reconciliation remains BD-130.
