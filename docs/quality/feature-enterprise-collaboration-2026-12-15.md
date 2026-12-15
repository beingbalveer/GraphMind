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
- `apps/api/alembic/versions/20261215_0014_add_collaboration.py` — additive,
  linear migration chained after the latest stage head `20261215_0013` (single Alembic head).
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
  subscription, presence messages, op size/frame/rate limits; presence traffic
  has its own rate window so cursor updates cannot starve op persistence).
- `apps/api/src/services/branch_merge.py` —
  deterministic sibling branch ordering by `(clock, actorId, opId)`,
  same-node conflict resolution with deterministic winner and retained losing
  variants (`metadata.branchMerge.mergedFrom`), `branchMerge` provenance
  metadata, idempotent retries, and persisted resolution rows. Pre-collaboration
  node content is retained as a legacy losing variant (`opId: "legacy"`), and
  sibling resolution locks the parent node row (`SELECT ... FOR UPDATE`) so
  concurrent branch creations serialize into one canonical ordering with
  distinct ranks and complete resolution rows.
- `apps/api/src/services/workspace_service.py` — integrates deterministic branch
  merge only when optional collaboration attribution is provided; authenticated
  HTTP node creation derives attribution from the session user (ignoring any
  client-supplied `collaboration.actorId`), locks the parent row for
  collaborative sibling creation, and single-user node creation keeps its
  existing response/metadata shape. Graph snapshot and chat list order
  collaborative siblings deterministically.
- `apps/api/src/routers/workspaces.py` — passes the authenticated user id into
  the node write path as the collaboration attribution source.
- `apps/api/src/schemas/workspace.py` — optional `collaboration` attribution on
  node create.
- `apps/api/src/config.py`, `.env.example` — `COLLABORATION_ENABLED` (default off)
  plus presence TTL/heartbeat, presence/op rate limits, op/frame/connection
  limits and op-log compaction settings; `NEXT_PUBLIC_COLLABORATION_ENABLED`
  documented.
- `apps/api/src/models/__init__.py`, `apps/api/src/main.py` — model registration
  and router wiring.

### Frontend
- `apps/web/src/lib/collaboration/crdt.ts` — TypeScript CRDT implementation
  matching Python canonical vectors byte-for-byte.
- `apps/web/src/lib/collaboration/collabApi.ts` — flag check, snapshot fetch and
  REST/WebSocket URL helpers.
- `apps/web/src/hooks/useCollaboration.ts` — feature-flagged WebSocket
  connection, snapshot sync, local layout op publication using the
  server-authenticated `self.userId` as CRDT actor id (matching server-normalized
  ops and tie-breaks), remote op application, reconnect with bounded exponential
  backoff + resync, presence cursor/typing/focus publishing (throttled cursors),
  heartbeat pings, stale peer cleanup, and graceful fallback state. Rejected
  op/persistence error frames immediately detach the collaboration transport so
  the existing REST layout path persists the local edit instead of dropping it.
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
  ordering and resolution rows, truly concurrent (`asyncio.gather`) sibling
  creation serialization (distinct ranks 0/1, shared complete
  `ordered_node_ids`), server-derived anti-spoofing provenance for editor
  writes, legacy/offline node content retained as a losing variant, deterministic
  conflict winner + retained loser provenance, idempotent retries, single-user
  metadata compatibility.
- `apps/api/tests/test_collab_sync.py` — additionally verifies presence traffic
  does not consume the op rate window while op frames remain capped.
- `apps/web/src/lib/collaboration/__tests__/crdt.test.ts` — shared vector parity
  with Python, dedupe, tie-break/tombstones, invalid ops.
- `apps/web/src/hooks/__tests__/useCollaboration.test.tsx` — flag-off inertness,
  snapshot/local op/presence/reconnect resync, authenticated actor identity +
  server-normalized same-clock echo convergence, rejected-op fallback to REST
  transport, socket failure backoff, presence sending.
- `apps/web/src/lib/collaboration/__tests__/layoutTransport.test.ts` — connected
  transport routing + REST fallback on disconnect, remote layout application.
- `apps/web/src/components/canvas/__tests__/canvas-presence.test.tsx` — cursors,
  typing indicators, inline presence, node avatars, empty/disabled hidden state.

## Review fixes (2026-12-15 retrigger)

`origin/stage` advanced to `372eef2` (Alembic heads through `20261215_0013`).
The branch was merged with current `origin/stage` and the collaboration migration
was re-chained as `20261215_0014_add_collaboration.py` with
`down_revision = "20261215_0013"`, updating stage migration head assertions in
`test_teach_back_migration.py`, `test_challenge_migration.py`, and
`test_study_planner_migration.py`. Accidental `node_modules` symlinks created by
the previous failed run were removed from version control.

Review findings addressed:
1. **Client/server CRDT actor identity** — `useCollaboration.ts` now captures
   the authenticated `self.userId` from the server snapshot into `actorIdRef`
   (and exposes it as `actorId`) and uses it for all locally-built ops, so
   client and server apply the same `(clock, actorId, opId)` tie-break. Regression
   tests cover local ops using `usr_self`, a server-normalized same-clock echo
   plus concurrent remote op, and convergence to identical state.
2. **Server-derived branch-merge attribution** — `routers/workspaces.py` passes
   `current_user.id` into `WorkspaceService.add_node_and_edge`, which overrides
   any client-supplied `collaboration.actorId` with the authenticated user id.
   The frontend uses the stable authenticated `actorId` from the collaboration
   snapshot. API tests prove editor/owner provenance equals the authenticated
   user and cannot be spoofed, including persisted resolution rows.
3. **Pre-existing node content preserved** — `merge_existing_attribution` keeps
   legacy content as a synthetic `opId: "legacy"` losing variant instead of
   dropping it in dedupe. Test covers a pre-collaboration node overwritten by a
   collaborative write and asserts the original content remains in `mergedFrom`.
4. **Concurrent sibling branch locking** — collaborative node creation locks
   the parent node row (`SELECT ... FOR UPDATE`) before inserting, and
   `finalize_sibling_resolution` re-locks the parent before reading siblings and
   rewriting ranks/resolution rows. A true `asyncio.gather` concurrent test
   asserts distinct ranks `0/1`, shared complete `ordered_node_ids`, identical
   outcomes across arrival orders, and correct provenance.
5. **Presence/op rate limits + rejected-op fallback** — presence frames use a
   separate `COLLAB_PRESENCE_RATE_LIMIT_PER_MINUTE` window (default 2400) while
   op frames retain `COLLAB_RATE_LIMIT_PER_MINUTE` (600). Client ignores
   presence-only rate errors and detaches the layout transport on op/persistence
   errors so `layoutPersistence` falls back to the REST PUT path instead of
   silently dropping the local edit. Tests cover both paths.

## Commands and results

The worktree had no installed `node_modules`; frontend checks used temporary
untracked symlinks to the repository's existing pnpm toolchain, with Vitest
resolving worktree sources through the local tsconfig alias (symlinks are not
committed). Backend checks used the repository virtualenv from the worktree root
(so `pythonpath` resolved worktree sources) and isolated `*_test` databases.

```bash
dropdb --if-exists graphmind_bd125_fix_test && createdb graphmind_bd125_fix_test
ENVIRONMENT=test DATABASE_URL="postgresql+asyncpg://balveerd@localhost:5432/graphmind_bd125_fix_test" \
  /Users/balveerd/Projects/AI/GraphMind/.venv/bin/python -m pytest \
  apps/api/tests/test_collab_crdt.py apps/api/tests/test_collab_sync.py \
  apps/api/tests/test_branch_merge.py apps/api/tests/test_teach_back_migration.py \
  apps/api/tests/test_challenge_migration.py apps/api/tests/test_study_planner_migration.py -q
# 25 passed, 2 warnings in 19.02s
```

```bash
dropdb --if-exists graphmind_bd125_fix_full_test && createdb graphmind_bd125_fix_full_test
ENVIRONMENT=test DATABASE_URL="postgresql+asyncpg://balveerd@localhost:5432/graphmind_bd125_fix_full_test" \
  /Users/balveerd/Projects/AI/GraphMind/.venv/bin/python -m pytest apps/api/tests -q
# 733 passed, 13 warnings in 129.32s (0:02:09)
```

```bash
/Users/balveerd/Projects/AI/GraphMind/.venv/bin/ruff check \
  apps/api/src/config.py apps/api/src/main.py apps/api/src/models/__init__.py \
  apps/api/src/models/collaboration.py apps/api/src/schemas/collaboration.py \
  apps/api/src/schemas/workspace.py apps/api/src/routers/collaboration.py \
  apps/api/src/routers/workspaces.py apps/api/src/services/branch_merge.py \
  apps/api/src/services/collab_crdt.py apps/api/src/services/collab_service.py \
  apps/api/src/services/collab_hub.py apps/api/src/services/workspace_service.py \
  apps/api/alembic/versions/20261215_0014_add_collaboration.py \
  apps/api/tests/test_collab_crdt.py apps/api/tests/test_collab_sync.py \
  apps/api/tests/test_branch_merge.py apps/api/tests/test_teach_back_migration.py \
  apps/api/tests/test_challenge_migration.py apps/api/tests/test_study_planner_migration.py
# All checks passed!
```
Repo-wide `ruff check apps/api/src apps/api/tests apps/api/alembic/versions`
additionally reports pre-existing import/unused issues in untouched baseline
files (`apps/api/tests/test_branch_integrity.py`,
`apps/api/tests/test_standalone_chat.py`).

```bash
ENVIRONMENT=test PYTHONPATH=apps/api/src:packages/ai-core/src \
  /Users/balveerd/Projects/AI/GraphMind/.venv/bin/python -m alembic heads
# 20261215_0014 (head)
```
Migration round-trip against fresh `graphmind_bd125_fix_mig_test` (base schema
seeded via metadata with collaboration tables dropped, stamped `20261215_0013`):
`alembic upgrade head` created `collab_documents`, `collab_ops`,
`branch_merge_resolutions`; `alembic downgrade 20261215_0013` removed them;
`alembic upgrade head` recreated them cleanly.

```bash
pnpm --filter @graphmind/web exec vitest run \
  src/lib/collaboration/__tests__/crdt.test.ts \
  src/hooks/__tests__/useCollaboration.test.tsx \
  src/components/canvas/__tests__/canvas-presence.test.tsx \
  src/lib/collaboration/__tests__/layoutTransport.test.ts
# 20 passed (4 files)
```

```bash
pnpm --filter @graphmind/web test
# 148 files passed, 804 tests passed in 72.29s
```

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
