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
- `apps/api/alembic/versions/20261215_0021_add_collaboration.py` — additive,
  linear migration chained after the latest stage head `20261216_0006_bd126_rbac` (single Alembic head; see Round-4 refresh below).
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
`down_revision = "20261215_0013"` (later superseded by the 2026-12-16 re-chain to
`20261215_0021` below), updating stage migration head assertions in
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

## Round-2 review fixes (2026-12-16)

`origin/stage` advanced to `a7f7a32` (Alembic chain through `20261215_0020_onboarding`).
The branch was merged with current `origin/stage` and all nine content conflicts
were resolved preserving both stage features and BD-125 collaboration behavior:
- `apps/api/src/models/__init__.py` — keep both collaboration and debate model registrations.
- `apps/api/tests/{test_challenge_migration,test_study_planner_migration,test_teach_back_migration}.py` — updated head assertions to `20261215_0021` (and retained stage's `20261215_0018` chain assertions); also updated stage-side head assertions in `test_debate_weekly_report_migration.py` and `test_social_learning_migration.py`; `test_canvas_view_state_migration.py` left unchanged.
- `apps/web/src/lib/canvas/layoutPersistence.ts` — keep stage's offline queue/operation-id/coalescing behavior plus BD-125 collaboration transport and REST fallback; remote layouts preserve local collapsed/focus view state.
- `apps/web/src/components/canvas/CanvasSurface.tsx` — keep stage's virtualization/minimap legend/focus dimming/`keepOld` drag behavior plus BD-125 presence layer, cursor publishing, and node avatars.
- `apps/web/src/components/canvas/GraphCanvas.tsx` — keep stage's canvas view-state/heatmap/weekly-report wiring plus BD-125 collaboration hook and presence props.
- `apps/web/src/components/chat/ChatContainer.tsx` — keep stage's prerequisite guidance, offline/suggestions chat input wiring, and roadmap features plus BD-125 presence/typing/attribution.
- `apps/web/src/components/chat/ChatInput.tsx` — keep both `onTypingChange` and stage's `offline`/`suggestions` props.
- Collaboration migration renamed to `apps/api/alembic/versions/20261215_0021_add_collaboration.py` with `revision = "20261215_0021"` and `down_revision = "20261215_0020_onboarding"`.
- Adapted collaboration layout construction and tests to stage's required `CanvasLayout` view-state fields (`collapsedNodeIds`, `focusMode`, `focusNodeId`).

## Commands and results

Frontend dependencies were installed in the worktree (untracked `node_modules`)
via `pnpm install --frozen-lockfile --offline` so new stage dependencies
(e.g. `dexie`) resolved; `node_modules` and `.next` are gitignored.
Backend checks used the repository virtualenv from the worktree root (so
`pythonpath` resolved worktree sources) and isolated `*_test` databases.

```bash
dropdb --if-exists graphmind_bd125_stage_test && createdb graphmind_bd125_stage_test
ENVIRONMENT=test DATABASE_URL="postgresql+asyncpg://balveerd@localhost:5432/graphmind_bd125_stage_test" \
  /Users/balveerd/Projects/AI/GraphMind/.venv/bin/python -m pytest \
  apps/api/tests/test_collab_crdt.py apps/api/tests/test_collab_sync.py \
  apps/api/tests/test_branch_merge.py apps/api/tests/test_teach_back_migration.py \
  apps/api/tests/test_challenge_migration.py apps/api/tests/test_study_planner_migration.py \
  apps/api/tests/test_debate_weekly_report_migration.py apps/api/tests/test_social_learning_migration.py -q
# 29 passed, 3 warnings in 15.27s
```

```bash
dropdb --if-exists graphmind_bd125_stage_full_test && createdb graphmind_bd125_stage_full_test
ENVIRONMENT=test DATABASE_URL="postgresql+asyncpg://balveerd@localhost:5432/graphmind_bd125_stage_full_test" \
  /Users/balveerd/Projects/AI/GraphMind/.venv/bin/python -m pytest apps/api/tests -q
# 845 passed, 18 warnings in 338.02s
```

```bash
/Users/balveerd/Projects/AI/GraphMind/.venv/bin/ruff check \
  apps/api/src/config.py apps/api/src/main.py apps/api/src/models/__init__.py \
  apps/api/src/models/collaboration.py apps/api/src/schemas/collaboration.py \
  apps/api/src/schemas/workspace.py apps/api/src/routers/collaboration.py \
  apps/api/src/routers/workspaces.py apps/api/src/services/branch_merge.py \
  apps/api/src/services/collab_crdt.py apps/api/src/services/collab_service.py \
  apps/api/src/services/collab_hub.py apps/api/src/services/workspace_service.py \
  apps/api/alembic/versions/20261215_0021_add_collaboration.py \
  apps/api/tests/test_collab_crdt.py apps/api/tests/test_collab_sync.py \
  apps/api/tests/test_branch_merge.py apps/api/tests/test_teach_back_migration.py \
  apps/api/tests/test_challenge_migration.py apps/api/tests/test_study_planner_migration.py \
  apps/api/tests/test_debate_weekly_report_migration.py apps/api/tests/test_social_learning_migration.py
# All checks passed!
```

```bash
ENVIRONMENT=test PYTHONPATH=apps/api/src:packages/ai-core/src \
  /Users/balveerd/Projects/AI/GraphMind/.venv/bin/python -m alembic heads
# 20261215_0021 (head)
```
Migration round-trip against fresh `graphmind_bd125_stage_mig_test` (minimal
`workspaces`/`nodes` schema seeded, stamped `20261215_0020_onboarding`):
`alembic upgrade head` created `collab_documents`, `collab_ops`,
`branch_merge_resolutions`; `alembic downgrade 20261215_0020_onboarding` removed
them; `alembic upgrade head` recreated them cleanly.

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
# 179 files passed, 994 tests passed
```

```bash
pnpm --filter @graphmind/web typecheck
# tsc --noEmit: passed
pnpm --filter @graphmind/web build
# Next.js 15.1.7 production build succeeded
```

## Round-3 stage refresh (2026-12-16)

`origin/stage` advanced to `a2df091` (BD-108 quiz, Alembic head
`20261216_0004_bd108_quiz`, `down_revision = 20261215_0020_onboarding`).
Merged `origin/stage` into `agent/coder/bd-125` (commit `9a6af5a`, plus this
evidence commit). Content conflicts were limited to the five head-assertion
tests (`test_challenge_migration.py`, `test_debate_weekly_report_migration.py`,
`test_social_learning_migration.py`, `test_study_planner_migration.py`,
`test_teach_back_migration.py`); each was resolved to assert the single new
head `20261215_0021`. `20261215_0021_add_collaboration.py` was re-chained with
`down_revision = "20261216_0004_bd108_quiz"` (same unique revision id),
`test_teach_back_migration.py` asserts the collaboration migration follows
`20261216_0004_bd108_quiz`, and the rest of the stage changes (quiz feature,
etc.) merged cleanly. No feature logic changed.

Re-verification on the refreshed branch:
- Alembic heads: `20261215_0021 (head)`.
- Targeted backend (`test_collab_crdt`, `test_collab_sync`, `test_branch_merge`,
  `test_quiz_migration`, `test_teach_back_migration`, `test_challenge_migration`,
  `test_study_planner_migration`, `test_debate_weekly_report_migration`,
  `test_social_learning_migration`) on fresh `graphmind_bd125_r3_test`:
  **31 passed** (14.13s).
- Full backend (`pytest apps/api/tests -q`) on fresh `graphmind_bd125_r3_full_test`:
  **860 passed** (166.31s).
- `ruff check` on all BD-125 backend/test/migration files plus quiz migration:
  **All checks passed**.
- Migration round-trip against fresh `graphmind_bd125_r3_mig_test` (minimal
  `workspaces`/`nodes` tables seeded, stamped `20261216_0004_bd108_quiz`):
  upgrade head created `collab_documents`, `collab_ops`,
  `branch_merge_resolutions`; downgrade to `20261216_0004_bd108_quiz` removed
  them; upgrade head recreated them; `alembic current` ends at
  `20261215_0021 (head)`.
- Focused web Vitest (`crdt.test.ts`, `useCollaboration.test.tsx`,
  `canvas-presence.test.tsx`, `layoutTransport.test.ts`): **20 passed** (4 files).
- Full web suite (`pnpm --filter @graphmind/web test`): **182 files, 1009 tests
  passed**.
- `pnpm --filter @graphmind/web typecheck`: passed.
- `pnpm --filter @graphmind/web build`: passed (Next.js 15.1.7).

## Round-4 stage refresh (2026-12-16)

`origin/stage` advanced to `f3ff526` (BD-122 curriculum and BD-126 enterprise
SSO/RBAC, Alembic head `20261216_0006_bd126_rbac`,
`20261216_0006_bd126_rbac -> 20261216_0005_bd122_curriculum -> 20261216_0004_bd108_quiz`).
Merged `origin/stage` into `agent/coder/bd-125` (merge commit `f3e6df9`, plus
this evidence commit). Content conflicts resolved:
- `apps/api/src/routers/workspaces.py` — kept stage's RBAC
  `authorize_workspace_permission(...PERM_CONTENT_CONTRIBUTE,
  branch_node_id=data.parent_id)` and passed the authenticated
  `current_user.id` as `authenticated_actor_id` to
  `WorkspaceService.add_node_and_edge` so collaboration attribution cannot be
  spoofed.
- `apps/api/tests/test_challenge_migration.py`,
  `test_debate_weekly_report_migration.py`, `test_social_learning_migration.py`,
  `test_study_planner_migration.py`, `test_teach_back_migration.py` — head
  assertions updated to the single new head `20261215_0021`.
- `apps/api/tests/test_auto_curriculum_migration.py` and
  `test_enterprise_rbac_sso_migration.py` — stage-side head assertions updated
  to `20261215_0021`.
- `20261215_0021_add_collaboration.py` re-chained with
  `down_revision = "20261216_0006_bd126_rbac"` (same unique revision id);
  `test_teach_back_migration.py` asserts that chain link. No feature logic
  changed.

Re-verification on the refreshed branch (2026-12-16):
- `alembic heads`: `20261215_0021 (head)`.
- `ruff check` on all Python files changed vs `origin/stage`: **All checks passed**.
- Targeted backend on fresh `graphmind_bd125_r4_test`
  (`test_collab_crdt`, `test_collab_sync`, `test_branch_merge`,
  `test_quiz_migration`, `test_teach_back_migration`,
  `test_challenge_migration`, `test_study_planner_migration`,
  `test_debate_weekly_report_migration`, `test_social_learning_migration`,
  `test_auto_curriculum_migration`, `test_enterprise_rbac_sso_migration`):
  **36 passed** (15.66s).
- Full backend (`pytest apps/api/tests -q`) on fresh
  `graphmind_bd125_r4_full_test`: **896 passed** (222.08s).
- Migration round-trip against fresh `graphmind_bd125_r4_mig_test` (minimal
  `workspaces`/`nodes` tables seeded, stamped `20261216_0006_bd126_rbac`):
  upgrade head created `collab_documents`, `collab_ops`,
  `branch_merge_resolutions`; downgrade to `20261216_0006_bd126_rbac` removed
  them (0 tables); upgrade head recreated them; `alembic current` ends at
  `20261215_0021 (head)`.
- Focused web Vitest (`crdt.test.ts`, `useCollaboration.test.tsx`,
  `canvas-presence.test.tsx`, `layoutTransport.test.ts`): **20 passed** (4 files).
- Full web suite (`pnpm --filter @graphmind/web test`): **185 files, 1033 tests
  passed**.
- `pnpm --filter @graphmind/web typecheck`: passed.
- `pnpm --filter @graphmind/web lint`: passed (pre-existing warnings only).
- `pnpm --filter @graphmind/web build`: passed (Next.js 15.1.7).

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
