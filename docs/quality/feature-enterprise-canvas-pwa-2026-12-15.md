# Enterprise 3.3 — Large canvas virtualization and offline-first PWA

Date: 15 December 2026
Issue: BD-128
Branch: `agent/coder/bd-128` (merge target `stage`)
Base commit: `158b4ff1a834e346f49fdf4b20362e2cfc6c545d`
Merged `origin/stage` during initial handoff (`3c4215a`, including BD-109 Feynman mode), during review follow-up (`372eef2`, including BD-114 code challenges, BD-113 active learning modes, and BD-110 mastery heatmap), in round 3 (`a57dc68`, including BD-129 connection pooling/read replicas and BD-119 keyboard navigation, prompt suggestions, and canvas focus/collapse/minimap), and in round 4 (`5d977b9`, including BD-124 mobile review/extensions and BD-121 social learning), re-chaining the Alembic migration after each new stage head so the branch has a single linear head (`20261215_0015` after round 3, `20261215_0016` after round 4).

## Scope implemented

### Canvas tile-chunking virtualization

- Added a pure deterministic spatial index in `apps/web/src/lib/canvas/tileVirtualization.ts`: world-coordinate viewport bounds from React Flow `{x,y,zoom}` + container size, 512px world tiles with one-tile overscan, visible item/edge queries, full-graph and subset bounds, pinned active/dragged items, and fit-viewport calculation.
- Wired tile virtualization into `CanvasSurface`:
  - Graphs at or below `CANVAS_VIRTUALIZATION_THRESHOLD` (300) keep the existing full-render path for small graphs and all existing interaction contracts.
  - Large graphs materialize/render only items in visible tiles plus the active/dragged item; edges are queried from the visible link index and cull to visible endpoints.
  - Container size is tracked with `ResizeObserver` and a window/fallback size; live `useViewport` drives visible tiles on pan/zoom.
  - Fit, center, auto-layout, and translate extent use full layout/spatial bounds rather than only rendered nodes.
  - Non-UI diagnostics on the surface wrapper: `data-virtualized`, `data-total-items`, `data-rendered-items`, `data-visible-tiles`, `data-tile-size`.
- Replaced the O(N²) overlap scan in `reconcilePositions` with a spatial hash grid while preserving the existing placement/ordering semantics for small and collapsed/expanded graphs.
- Raised layout persistence/API bounds to support 10k+ layouts: cached draft position validation to 20,000 in `layoutPersistence.ts`; API schema positions to 20,000 and `topology_key` to 2,000,000. Added additive migration `20261215_0016_expand_canvas_topology_key.py` (down revision `20261215_0015`, after stage's social-learning migration) to widen `canvas_layouts.topology_key` to `Text` so real 10k topology keys can be stored; model, schema view-state fields/validators, and regression migration tests updated.

### Offline-first PWA and sync queue

- Added Next.js web app manifest (`apps/web/src/app/manifest.ts` -> `/manifest.webmanifest`), root layout manifest metadata and guarded `ServiceWorkerRegistrar` (`apps/web/src/components/pwa/ServiceWorkerRegistrar.tsx`), and `apps/web/public/sw.js` app-shell/static-asset service worker.
  - The service worker only handles same-origin GET static/app-shell requests; `/api/`, `/auth/` and all non-GET mutations are never intercepted or cached.
  - `/sw.js` and `/manifest.webmanifest` are publicly reachable without session cookies: `apps/web/src/middleware.ts` serves them before auth and excludes them from the matcher.
  - `ServiceWorkerRegistrar` waits for authenticated, non-loading auth state, so it skips the unauthenticated `/login` attempt and registers after client-side login without a root-layout remount.
  - `next.config.ts` adds no-cache/`Service-Worker-Allowed` headers for `/sw.js` and no-cache for the manifest.
  - Registration is a safe no-op when service workers are unsupported or registration fails; a small `SKIP_WAITING` message handler supports updates.
- Added Dexie-backed offline storage (`apps/web/src/lib/offline/db.ts`) with in-memory fallback on IndexedDB absence/runtime failures:
  - Graph snapshots keyed per workspace/chat, workspace metadata and chat-list cache (`graphCache.ts`).
  - Cache cleared on logout (`AuthContext.tsx`) including drafts and pending writes.
  - `workspaceApi.ts` caches successful graph/workspace/chat reads and falls back to cached data on network failure, marking cached mode via the status store; scoped keys prevent cross-workspace/chat leakage.
- Added conflict-safe pending layout write queue (`apps/web/src/lib/offline/syncQueue.ts`) integrated with `layoutPersistence.ts`:
  - Coalesces latest layout per canvas while preserving the original base revision and operation id.
  - Serial flush on startup/reconnect via `useOfflineStatus`; clears a record only after server acknowledgement; re-bases newer coalesced edits after an in-flight acknowledgement.
  - Idempotent replay: HTTP 409 whose remote layout equals the queued payload acknowledges the write; a genuine 409 keeps the local draft, marks conflict, pauses auto-flush, and surfaces the existing reload action rather than overwriting.
  - Newer-edit save failures enqueue pending writes; every later edit while a failed save is queued coalesces into the pending record (serialized queue-record writes), so reconnects flush the newest layout with the original base revision and operation id.
  - Direct retries wait for queued record writes; an acknowledged direct save clears a matching pending record and drops an older queued payload that predates the direct save instead of rebasing stale data over the newer server layout. Only payloads queued after the direct save started are rebased and kept; conflicted drafts still require the existing reload action and localStorage recovery draft remains intact.
- Added offline UX (`apps/web/src/components/pwa/OfflineStatus.tsx`, `apps/web/src/hooks/useOfflineStatus.ts`):
  - Accessible `role="status"` header badge driven by browser `online`/`offline` events plus pending/cached/conflict/storage state; includes degraded messaging when offline storage is unavailable.
  - Cached-data read-only banner in `ChatContainer` when serving cached workspace data; reconnect refreshes workspace chats and the active chat tree.
  - Chat composer is disabled offline and content mutations (send, branch send, regenerate/edit/rate, resume/retry save, topic/context, chat/branch delete/rename/pin, new chat, lesson start) are guarded; canvas layout drag/viewport writes continue through the offline queue.

## Changed files

| Area | Files |
| --- | --- |
| Canvas virtualization | `apps/web/src/lib/canvas/tileVirtualization.ts`, `apps/web/src/lib/canvas/layoutState.ts`, `apps/web/src/lib/canvas/layoutPersistence.ts`, `apps/web/src/components/canvas/CanvasSurface.tsx` |
| Offline/PWA | `apps/web/src/lib/offline/{db,graphCache,status,syncQueue}.ts`, `apps/web/src/hooks/useOfflineStatus.ts`, `apps/web/src/components/pwa/{OfflineStatus,ServiceWorkerRegistrar}.tsx`, `apps/web/src/middleware.ts`, `apps/web/src/app/manifest.ts`, `apps/web/src/app/layout.tsx`, `apps/web/public/sw.js`, `apps/web/next.config.ts` |
| Shell/data/UX wiring | `apps/web/src/lib/workspaceApi.ts`, `apps/web/src/components/chat/{ChatContainer,ChatInput}.tsx`, `apps/web/src/components/layout/MainHeader.tsx`, `apps/web/src/context/AuthContext.tsx` |
| API/migration | `apps/api/src/schemas/canvas.py`, `apps/api/src/models/canvas.py`, `apps/api/alembic/versions/20261215_0016_expand_canvas_topology_key.py`, `apps/api/tests/test_canvas_layout.py`, `apps/api/tests/test_canvas_topology_key_migration.py`; single-head assertions updated in `apps/api/tests/test_teach_back_migration.py`, `test_challenge_migration.py`, `test_study_planner_migration.py`, `test_social_learning_migration.py` |
| Dependencies | `apps/web/package.json`, `pnpm-lock.yaml` (`dexie`, `fake-indexeddb` dev) |
| Tests | `apps/web/src/__tests__/middleware.test.ts`, `apps/web/src/lib/canvas/__tests__/tileVirtualization.test.ts`, `apps/web/src/lib/canvas/__tests__/layoutState.test.ts`, `apps/web/src/hooks/__tests__/useCanvasLayout.test.tsx`, `apps/web/src/components/canvas/__tests__/canvas-virtualization.test.tsx`, `apps/web/src/components/pwa/__tests__/offline-status.test.tsx`, `apps/web/src/components/pwa/__tests__/service-worker.test.ts`, `apps/web/src/components/pwa/__tests__/service-worker-registrar.test.tsx`, `apps/web/src/lib/offline/__tests__/offline-cache.test.ts`, `apps/web/src/lib/offline/__tests__/offline-api.test.ts`, `apps/web/src/lib/offline/__tests__/sync-queue.test.ts` |

## Review follow-up (round 2)

- **PWA assets behind auth**: made `/sw.js` and `/manifest.webmanifest` public in `middleware.ts` (and excluded from the matcher), gated `ServiceWorkerRegistrar` on authenticated auth state with retry after login, updated existing registrar tests and added `service-worker-registrar.test.tsx` (unauthenticated skip → login registration without remount, unsupported no-op) plus middleware public-asset/matcher tests. Verified against the production build with unauthenticated requests: `/sw.js` returns `200 application/javascript` and `/manifest.webmanifest` returns `200 application/manifest+json`, while `/` and `/w/ws-1` still return `307` to `/login`.
- **Offline queue lost later edits / replayed stale payload**: `layoutPersistence.ts` now coalesces every edit while a failed save is queued through a serialized queue-record chain; direct retry waits for queued writes; `confirmCanvasWriteAcknowledged` takes the direct-save start timestamp, clears matching records, drops older queued payloads, and rebases only payloads queued after the direct save started. Added regression tests for save failure → second edit → reconnect flush, save failure → second edit → retrySave → queue flush (no stale replay), plus direct-ack stale-drop/newer-rebase unit tests.
- **Behind `origin/stage` / duplicate migration**: merged `origin/stage` (`372eef2`), resolved `ChatContainer.tsx`/`ChatInput.tsx` overlap by keeping both Socratic mode and offline guards, and re-chained the canvas migration as `20261215_0014` (`down_revision = "20261215_0013"`) with migration test path updated; `alembic heads` reports single head `20261215_0014`.

## Review follow-up (round 3 — merge current `stage` and re-chain migration)

- **Merged `origin/stage` (`a57dc68`) into `agent/coder/bd-128`** and resolved all 9 conflicting files preserving both sides: API model/schema/tests keep stage view-state fields, validators, and tests alongside raised 20,000-position / 2,000,000-topology-key bounds and the 10k layout test; `CanvasSurface.tsx` keeps BD-119 focus dimming/minimap zones/minimap legend alongside tile virtualization; `ChatContainer.tsx`/`ChatInput.tsx` keep BD-119 keyboard-first navigation, prompt suggestions, revision queue, and Socratic mode together with offline guards; `layoutPersistence.ts` keeps stage's `normalizeCanvasLayout` and cached-draft view-state validation. `canvasLayoutSignature` in `apps/web/src/lib/offline/syncQueue.ts` now includes `collapsedNodeIds`, `focusMode`, and `focusNodeId`, so collapse/focus edits are not dropped by offline coalescing/dedup. BD-128 test fixtures were updated with the required view-state fields introduced by stage's `CanvasLayout` type.
- **Re-chained migration**: renamed/re-chained the topology-key migration to unique revision `20261215_0015` with `down_revision = "20261215_0014"` (after stage's `20261215_0014_add_canvas_view_state.py`), and updated the hardcoded migration path in `apps/api/tests/test_canvas_topology_key_migration.py`.
- **Verification after merge**: all checks rerun on the merged tree (see below).

## Review follow-up (round 4 — merge current `stage` and resolve migration head)

- **Merged `origin/stage` (`5d977b9`) into `agent/coder/bd-128`** and resolved the single conflict in `apps/web/src/lib/workspaceApi.ts`'s top-level imports, preserving both BD-121's `ForkedFrom` type import/usage and BD-128's offline `graphCache`/`status` imports.
- **Re-chained migration**: stage's `20261215_0015_add_social_learning.py` (BD-121) already claimed revision `20261215_0015`, so the topology-key migration was renamed/re-chained to `20261215_0016_expand_canvas_topology_key.py` with `revision = "20261215_0016"` and `down_revision = "20261215_0015"`. Updated the hardcoded migration path in `apps/api/tests/test_canvas_topology_key_migration.py` and the single-linear-head assertions in `test_teach_back_migration.py`, `test_challenge_migration.py`, `test_study_planner_migration.py`, and `test_social_learning_migration.py` to `20261215_0016`.
- **Verification after merge**: all checks rerun on the merged tree (see below); no API/runtime code changed beyond the import conflict resolution.

## Commands and results

All commands run on the task branch after merging `origin/stage` (`5d977b9`) and re-chaining migration `20261215_0016`.

| Check | Command | Result |
| --- | --- | --- |
| Web typecheck | `pnpm --filter @graphmind/web typecheck` | Passed (no errors) |
| Web lint | `pnpm --filter @graphmind/web lint` | Passed (only pre-existing warnings in untouched files) |
| Web production build | `pnpm --filter @graphmind/web build` | Passed; `/manifest.webmanifest` route present and static app shells generated |
| Web Vitest suite | `pnpm --filter @graphmind/web test` | 164 files passed, 898 tests passed (includes merged `stage` tests from BD-124/BD-121 and new virtualization/PWA/offline/middleware/registrar/regression tests) |
| API canvas/migration tests | `ENVIRONMENT=test DATABASE_URL="postgresql+asyncpg://balveerd@localhost:5432/graphmind_bd128_merge_r4_test" /Users/balveerd/Projects/AI/GraphMind/.venv/bin/python -m pytest apps/api/tests/test_canvas_layout.py apps/api/tests/test_canvas_topology_key_migration.py apps/api/tests/test_canvas_view_state_migration.py apps/api/tests/test_social_learning_migration.py apps/api/tests/test_challenge_migration.py apps/api/tests/test_study_planner_migration.py apps/api/tests/test_teach_back_migration.py -q` | 17 passed (10,000-position layout, 150,000-char topology key acceptance, stage view-state/social-learning/challenge/planner/teach-back migration round trips, and single-linear-head assertions on a fresh test database) |
| API lint | `/Users/balveerd/Projects/AI/GraphMind/.venv/bin/python -m ruff check` on changed API files | All checks passed |
| Alembic heads | `PYTHONPATH=apps/api/src ENVIRONMENT=test DATABASE_URL="postgresql+asyncpg://balveerd@localhost:5432/graphmind_bd128_merge_test" /Users/balveerd/Projects/AI/GraphMind/.venv/bin/python -m alembic -c alembic.ini heads` | Single head `20261215_0016 (head)` |
| Production auth boundary check | `next start` + unauthenticated `curl` to `/sw.js`, `/manifest.webmanifest`, `/`, `/w/ws-1` (verified in round 3; build re-run in round 4) | `200 application/javascript`, `200 application/manifest+json`, `307 /login`, `307 /login?next=%2Fw%2Fws-1` |

Focused new frontend tests also passed independently before the full run: tile virtualization math/subsetting/10k tests, 10k component rendering/pan/selection/drag/fit/center/auto-layout tests, spatial reconciliation 10k test, offline cache IndexedDB/fallback/clear tests, workspace API offline fallback tests, sync queue coalesce/serial/retry/idempotent-409/conflict/direct-ack tests, offline status/reconnect composer tests, service-worker/manifest contract tests, middleware public-asset tests, and registrar login-flow tests. Regression tests cover offline edit coalescing and stale-queue prevention.

## Acceptance mapping

- **Virtualization tests show only visible tiles/nodes render while all graph data remains available**: `tileVirtualization.test.ts` proves bounded visible item/edge queries at 10k with `itemById`/`positions` still holding all 10,000 items and full/subset bounds; `canvas-virtualization.test.tsx` asserts 10,000 total items with `<120` rendered DOM nodes/tiles, visible-edge culling, pan subset updates, selection, drag persistence callback, full-bounds translate extent, fit/center/auto-layout on full layout, and unchanged small-graph full render.
- **PWA build/manifest/service worker present**: production build succeeds with `/manifest.webmanifest`; `service-worker.test.ts` verifies manifest fields, layout/registrar wiring, no-cache headers, and that `/api/`/auth/non-GET requests are never intercepted; `middleware.test.ts` and `service-worker-registrar.test.tsx` verify unauthenticated `/sw.js` and `/manifest.webmanifest` access and registration after login.
- **Sync logic tested**: `sync-queue.test.ts`, `offline-cache.test.ts`, `offline-api.test.ts`, `offline-status.test.tsx`, and `useCanvasLayout.test.tsx` cover Dexie caching, fallback when IndexedDB is unavailable/failing, cache clearing on logout, network fallback scoping, coalescing, serial flush, ack-only clearing, retry idempotency, conflict preservation, stale queued payload dropping, reconnect flush, offline composer disablement, and degraded status messaging.
- **Existing suite green**: full web Vitest suite and focused API canvas tests pass; lint/typecheck/build pass.

## Limitations

- No external deployment, no live provider/search calls, no live browser devtools offline walkthrough, and no manual 10k fixture pan/zoom performance profiling were performed. Verification is deterministic/headless/unit/component-level with mocks and `fake-indexeddb`; visual smoothness and real service-worker install/update prompt behavior remain manual reviewer checks.
- Offline scope is read-only workspace graph/chat traversal plus queued canvas layout writes; full offline chat/message/branch creation, offline navigation beyond cached workspace data, CRDT/multiplayer, and backend pooling/replicas remain out of scope per plan.
- The API validation bound increase required an additive `topology_key` column widening migration (`20261215_0016`, after stage's `20261215_0015` social-learning migration) because the existing `varchar(100000)` column cannot store real 10k-node topology keys; no other database schema changes were made.
- Existing lint warnings in unrelated files remain unchanged.
