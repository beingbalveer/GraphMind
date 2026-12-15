# Smart Discovery (Phase 7 §4.1, §4.2, §4.4) — 2026-12-15

Branch: `agent/coder/bd-112` (targets `stage`). Issue: BD-112.

## What changed

- `apps/api/src/schemas/discovery.py` — camelCase API schemas for related ghost
  suggestions, suggestion acceptance, cross-workspace matches, and web-enrichment
  responses.
- `apps/api/src/services/discovery_service.py` — discovery service:
  - related-concept candidates from workspace `ConceptModel` rows (unexplored
    only) plus `DOMAIN_CONCEPTS_CATALOG`, ranked with pgvector node/concept
    embeddings (or a single explicit embedding batch) and lexical/domain
    relations, excluding current, linked, and explored concepts; implicit
    non-test mock embeddings are rejected with an honest unavailable response;
  - acceptance validates the source node in the workspace and persists a real
    `user` prompt node via `WorkspaceService.add_node_and_edge` with
    `origin: discovery_related` metadata, creating/linking the explored concept;
  - owner-scoped cross-workspace matching (`Workspace.owner_id == owner_id`,
    current workspace excluded) across concepts and node titles/highlighted
    contexts/linked concepts, returning workspace/node/chat references;
  - web-grounded enrichment using the existing `SearchBackend` /
    `GeminiSearchBackend` abstraction, bounded results, `[Web Source]` assistant
    child node with untrusted-evidence metadata, and structured honest errors
    (`SEARCH_NOT_CONFIGURED`, `SEARCH_UNAVAILABLE`, `SEARCH_UNGROUNDED`) with no
    node created on failure. Live search is disabled in test environments and
    tests inject fake backends.
- `apps/api/src/routers/discovery.py` — authenticated discovery routes under
  `/api/v1/workspaces/{workspace_id}/discovery` with `require_workspace_read`
  for reads and `require_workspace_write` for accept/enrich.
- `apps/api/src/main.py` — registers the discovery router.
- `apps/api/tests/test_smart_discovery.py` — deterministic non-live fixtures:
  related suggestions/accept/persistence, unavailable embeddings, membership and
  viewer-role isolation, owner-scoped cross-workspace linking (including shared
  membership non-leak), fake-backed enrichment success, and honest
  unavailable/error/empty states that create nothing.
- `apps/web/src/lib/discoveryApi.ts` — typed frontend client and canonical
  cross-workspace link helper (uses `@/lib/urls`).
- `apps/web/src/components/canvas/GhostSuggestions.tsx` — accessible ghost-node
  suggestion panel with loading/error/retry/unavailable states and accept flow.
- `apps/web/src/components/canvas/CrossWorkspaceNotice.tsx` — non-intrusive
  same-owner workspace notice linking through canonical URLs and hiding when
  there are no matches.
- `apps/web/src/components/canvas/EnrichNodeAction.tsx` — accessible
  `Enrich this node` action with loading/success/honest-error states.
- `apps/web/src/components/canvas/GraphCanvas.tsx` — computes the active
  assistant node, wires ghost suggestions, cross-workspace notice, and
  enrichment dock; notifies hosts after a node is created.
- `apps/web/src/components/canvas/ThreadGraphNode.tsx` — exposes `Enrich this
  node` in the existing per-node action menu.
- `apps/web/src/components/chat/ChatContainer.tsx` — refreshes the graph
  snapshot, loads the updated tree, and selects a newly created discovery or
  enrichment node.
- `apps/web/src/components/canvas/__tests__/smart-discovery.test.tsx` — frontend
  ghost/notice/enrichment/menu/canvas integration tests.
- `apps/web/src/lib/__tests__/discoveryApi.test.ts` — API payload and canonical
  URL helper tests.
- `apps/web/src/components/canvas/__tests__/knowledge-canvas.test.tsx` — canvas
  primitive/token compliance scan includes the three new canvas components.

No database migration or new table was required. No shared status files
(`docs/ROADMAP.md`, `docs/PRD.md`, `docs/integration/HANDOFF.md`,
`docs/integration/LEARNING_STUDIO_BACKLOG.md`) were edited.

## Commands and results

Backend tests ran against the isolated `graphmind_codex_roadmap_test` database:

```bash
ENVIRONMENT=test DATABASE_URL="postgresql+asyncpg://balveerd@localhost:5432/graphmind_codex_roadmap_test" \
  /Users/balveerd/Projects/AI/GraphMind/.venv/bin/python -m pytest \
  apps/api/tests/test_smart_discovery.py apps/api/tests/test_search_discovery.py \
  apps/api/tests/test_semantic_search.py apps/api/tests/test_workspace_rbac.py -q
# 13 passed
```

```bash
/Users/balveerd/Projects/AI/GraphMind/.venv/bin/ruff check \
  apps/api/src/routers/discovery.py apps/api/src/services/discovery_service.py \
  apps/api/src/schemas/discovery.py apps/api/tests/test_smart_discovery.py apps/api/src/main.py
# All checks passed!

/Users/balveerd/Projects/AI/GraphMind/.venv/bin/python -m mypy \
  apps/api/src/routers/discovery.py apps/api/src/services/discovery_service.py \
  apps/api/src/schemas/discovery.py apps/api/tests/test_smart_discovery.py
# Success: no issues found in 4 source files
```

Frontend verification (isolated worktree; `pnpm install --offline --frozen-lockfile`
populated dependencies from the local store):

```bash
pnpm --filter @graphmind/web exec vitest run \
  src/components/canvas/__tests__/smart-discovery.test.tsx \
  src/lib/__tests__/discoveryApi.test.ts \
  src/components/canvas/__tests__/knowledge-canvas.test.tsx \
  src/components/canvas/__tests__/canvas-interactions.test.tsx \
  src/components/canvas/__tests__/knowledge-signals-lsi042.test.tsx
# 5 files, 26 passed

pnpm --filter @graphmind/web exec vitest run \
  src/components/chat/__tests__/chat-container.test.tsx \
  src/components/__tests__/scope-4-surfaces.test.tsx
# 2 files, 29 passed

pnpm --filter @graphmind/web typecheck
# passed
```

The full frontend suite was also run (`pnpm --filter @graphmind/web test`):
133 files, 731 tests passed.

## Limitations

- Related-concept candidates come from existing workspace concepts plus the
  finite `DOMAIN_CONCEPTS_CATALOG`; topics outside that catalog still receive
  ranked candidate suggestions from the catalog via embedding/lexical scoring,
  but catalog coverage (not unlimited web/concept discovery) bounds breadth.
  With no configured embedding provider in production, the endpoint returns an
  honest `available: false` (`embedding_unavailable`) instead of mock-derived
  suggestions.
- Cross-workspace linking matches normalized concept names, node titles, and
  highlighted contexts only; it does not perform semantic content search across
  other workspaces. Shared memberships are intentionally excluded—only
  same-owner workspaces are surfaced.
- Web-grounded enrichment was verified with an injected fake `SearchBackend`
  success path and with unconfigured/error/empty honest-failure paths. No live
  Google search/grounding call was made (per issue constraints); production
  requires `GEMINI_API_KEY`/`GOOGLE_API_KEY` and returns `SEARCH_NOT_CONFIGURED`
  (with `nextAction: configure_search`) when absent.
- No UI browser walkthrough was performed in this run; verification is via
  deterministic component tests, accessibility labels, compliance scans, and
  TypeScript typecheck.
- No migration was added; the feature is additive over existing tables.
