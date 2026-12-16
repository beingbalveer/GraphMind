# Enterprise 3.3 connection pooling & read replicas — evidence record

Date: 15 December 2026
Branch: `agent/coder/bd-129` (based on commit `2ff8da01b2ee1d15f565605b35728f6f12f5ac66`;
merged `origin/stage` commit `3c4215a` before handoff because `stage` had advanced)
Issue: BD-129

## Scope delivered

- Optional `REPLICA_DATABASE_URL` read-replica configuration with URL
  normalization, blank/equal-to-primary fallback, lazy replica engine/session
  factory, no-commit `get_read_db` dependency, and credential-free health
  status.
- Read-only routing for `POST /api/v1/workspaces/{workspace_id}/search/semantic`,
  `POST /api/v1/workspaces/{workspace_id}/search`, and
  `GET /api/v1/workspaces/{workspace_id}/discover/links`; all writes,
  authorization, and other endpoints remain on the primary `get_db`.
- Additive `/healthz` `read_replica` object (`configured`, `active`, `target`,
  `host`).
- Optional `pgbouncer` compose service under the `pooling` profile with
  transaction pooling defaults, health check, Postgres health dependency, and
  `REPLICA_DATABASE_URL` passthrough to API/worker without changing the
  default compose startup.
- `.env.example` example variables, operator documentation at
  `docs/operations/pgbouncer-read-replicas.md`, and README documentation link.
- Unit tests covering URL normalization/fallback, engine/factory binding,
  read-session rollback/close behavior, endpoint routing, and health output;
  no live replica is contacted.

## Changed files

- `.env.example`
- `README.md`
- `apps/api/src/config.py`
- `apps/api/src/database.py`
- `apps/api/src/main.py`
- `apps/api/src/routers/workspaces.py`
- `apps/api/tests/test_read_replica_routing.py` (new)
- `docker-compose.yml`
- `docs/operations/pgbouncer-read-replicas.md` (new)
- `docs/quality/feature-enterprise-pool-replicas-2026-12-15.md` (new)

No database migration or schema change is included; the existing linear
Alembic history is untouched. Shared status docs (`docs/ROADMAP.md`,
`docs/PRD.md`, `docs/integration/HANDOFF.md`,
`docs/integration/LEARNING_STUDIO_BACKLOG.md`) were not edited.

## Commands and results

Environment: isolated local PostgreSQL test database
`graphmind_bd129_test` (`ENVIRONMENT=test`,
`DATABASE_URL=postgresql+asyncpg://balveerd@localhost:5432/graphmind_bd129_test`).

| Command | Result |
| --- | --- |
| `uv sync --all-packages` (with task-local `UV_CACHE_DIR`) | Installed workspace dependencies into the temporary task environment. |
| `uv run pytest apps/api/tests/test_read_replica_routing.py apps/api/tests/test_middleware.py apps/api/tests/test_semantic_search.py apps/api/tests/test_search_discovery.py -q` | **28 passed** |
| `uv run pytest apps/api/tests/test_read_replica_routing.py apps/api/tests/test_roadmap_service.py -q` | **24 passed** after fixing test settings isolation |
| `uv run pytest -q` (pre-merge branch) | **741 passed, 8 warnings** |
| `uv run pytest -q` (final branch after merging `origin/stage`) | **749 passed, 9 warnings** (warnings are existing Starlette deprecation notices) |
| `uv run ruff check apps/api/src/config.py apps/api/src/database.py apps/api/src/main.py apps/api/src/routers/workspaces.py apps/api/tests/test_read_replica_routing.py` | **All checks passed** |
| `uv run ruff check .` | 3 pre-existing issues in `apps/api/tests/test_standalone_chat.py` (unsorted imports and unused `GenerationResult` import); unrelated to this change |
| `uv run mypy apps/api/src/database.py apps/api/src/config.py apps/api/src/main.py apps/api/tests/test_read_replica_routing.py` | **Success: no issues found in 4 source files** (note: `routers/workspaces.py` has a pre-existing `no-any-return` diagnostic) |
| Python YAML parse of `docker-compose.yml` (PyYAML; Docker CLI unavailable in sandbox) | Parsed successfully: services `postgres, redis, pgbouncer, api, roadmap-worker, web`; verified `pgbouncer` profile, port mapping, Postgres health dependency, and API replica passthrough. `docker compose config -q` could not be run because Docker is not installed in this environment. |

## Test coverage summary

`apps/api/tests/test_read_replica_routing.py` (20 tests):

- Unset and blank replica URL fallback to primary.
- `postgresql://` normalization to asyncpg and credential-free health host
  reporting.
- Replica URL equal to primary after normalization falls back to primary.
- Replica engine is lazy and distinct; read session factory binds it; primary
  factory stays bound to primary.
- Unset/duplicate replica reuses primary engine/factory.
- `get_read_db` yields the session, rolls back once, never commits, closes the
  session, and propagates exceptions.
- Three read-only search/discovery endpoints resolve to `get_read_db`; six
  representative workspace read/write endpoints remain on `get_db`.
- `/healthz` reports primary when replica is unset and active replica host
  without leaking username or password when configured.

## Limitations / follow-up

- Actual read-replica provisioning, replication, failover, load-balancer health
  checks, and production PgBouncer deployment were not performed (out of scope;
  no external deployment or live provider spend).
- Replica lag is an accepted trade-off for search/discovery routes and is
  documented in `docs/operations/pgbouncer-read-replicas.md`.
- Docker is unavailable in the sandbox, so compose validation used YAML parsing
  plus structural assertions rather than `docker compose config`; the PgBouncer
  image was not pulled or started.
- PgBouncer transaction pooling requires asyncpg prepared-statement cache
  disabling (`?prepared_statement_cache_size=0`) or session pooling; this is
  documented, not auto-wired into `DATABASE_URL` defaults, so local development
  remains unchanged.
- Shared status documents remain for BD-130 reconciliation.
