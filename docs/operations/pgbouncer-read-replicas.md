# Connection pooling (PgBouncer) and read replicas

Operator notes for the optional enterprise database topology features. Both are
off by default: existing local development and `docker compose up` behavior is
unchanged when `REPLICA_DATABASE_URL` is unset and the `pooling` profile is not
enabled.

## Read-replica routing

Configure an optional secondary database with `REPLICA_DATABASE_URL`. Plain
`postgresql://` URLs are normalized to `postgresql+asyncpg://`; credentials are
never logged.

| Configuration | Read target | Behavior |
| --- | --- | --- |
| Unset or blank | Primary | Read helpers reuse the primary engine and session factory. |
| Normalizes to the same URL as `DATABASE_URL` | Primary | Falls back to primary; no duplicate pool is created. |
| Distinct URL | Replica | A lazy replica engine/session factory serves read-only routes. |

The read-only session dependency (`get_read_db`) never commits: it rolls back
and closes the session on success and on error. Authorization and permission
checks still run against the primary database, and all writes, chat/RAG flows,
and other routers remain on the primary.

Heavy read endpoints routed to the replica when configured:

- `POST /api/v1/workspaces/{workspace_id}/search/semantic`
- `POST /api/v1/workspaces/{workspace_id}/search`
- `GET /api/v1/workspaces/{workspace_id}/discover/links`

### Health indication

`GET /healthz` reports the read-replica state without pinging the database or
exposing credentials (only the hostname is shown):

```json
{
  "status": "healthy",
  "service": "graphmind-api",
  "version": "0.1.0",
  "timestamp": "2026-12-15T09:00:00+00:00",
  "environment": "production",
  "read_replica": {
    "configured": true,
    "active": true,
    "target": "replica",
    "host": "replica.internal"
  }
}
```

When unset, `read_replica` reports `configured: false`, `active: false`,
`target: "primary"`, and `host: null`.

### Replica lag caveat

This routing does not provide synchronous replication or read-after-write
consistency. Search and discovery results can briefly lag behind writes on the
primary. Permission data is checked on the primary, so a newly created
workspace may not have its content visible on the replica immediately; clients
should retry or fall back to the primary for strongly consistent reads if that
matters for their workflow. Actual replica provisioning, failover, and
load-balancing health checks are infrastructure responsibilities and out of
scope for the application code.

## PgBouncer service

The repository's `docker-compose.yml` includes an optional `pgbouncer` service
under the `pooling` profile, backed by the env-driven
`edoburu/pgbouncer:latest` image. It uses PostgreSQL transaction pooling by
default and does not start during a normal `docker compose up`.

```bash
# Start PostgreSQL plus the pooler
docker compose --profile pooling up -d postgres pgbouncer
```

The container listens on PostgreSQL's standard port 5432 internally and is
published on host port `${PGBOUNCER_PORT:-6432}`. It depends on the Postgres
health check and exposes its own `pg_isready` health check.

### Configuration variables

All settings have development-safe defaults in `docker-compose.yml`; override
them in your local `.env` or deployment environment. Do not commit real
credentials.

| Variable | Default | Purpose |
| --- | --- | --- |
| `PGBOUNCER_PORT` | `6432` | Host port mapped to the pooler. |
| `PGBOUNCER_POOL_MODE` | `transaction` | PgBouncer pool mode (`transaction` or `session`). |
| `PGBOUNCER_MAX_CLIENT_CONN` | `200` | Maximum client connections accepted by PgBouncer. |
| `PGBOUNCER_DEFAULT_POOL_SIZE` | `20` | Server connections pooled per user/database pair. |
| `PGBOUNCER_MIN_POOL_SIZE` | `5` | Minimum server connections kept warm. |
| `PGBOUNCER_RESERVE_POOL_SIZE` | `5` | Extra server connections reserved for peaks. |
| `POSTGRES_USER` / `POSTGRES_PASSWORD` / `POSTGRES_DB` | compose defaults | Backend database credentials passed to the pooler. |

The API service also receives `REPLICA_DATABASE_URL` from the compose
environment (empty by default). The pooler is not wired into the API by
default, so local development keeps direct Postgres connections. To route the
application through PgBouncer, point `DATABASE_URL` (and optionally
`REPLICA_DATABASE_URL` at a second pooler/replica) at the pooler and disable
asyncpg's prepared-statement cache for transaction pooling:

```env
DATABASE_URL=postgresql+asyncpg://graphmind:graphmind_secret@localhost:6432/graphmind_db?prepared_statement_cache_size=0
```

### Pool modes and asyncpg prepared statements

- **Transaction pooling** (default) multiplexes server connections at
  transaction boundaries. It gives the best connection reuse for short
  request-scoped sessions, but PostgreSQL session state and named prepared
  statements cannot span transactions safely.
- **Session pooling** keeps a server connection for the client's whole session.
  It is compatible with session state and prepared statements, at the cost of
  less multiplexing.
- **asyncpg caveat:** SQLAlchemy's asyncpg dialect caches prepared statements
  per connection (`prepared_statement_cache_size`, default 100). With
  PgBouncer transaction pooling, a prepared statement created on one pooled
  server connection may not exist on the next. Disable the cache with
  `?prepared_statement_cache_size=0` in the asyncpg URL (as shown above) or
  `connect_args={"prepared_statement_cache_size": 0}`, or use session pooling.
  Newer PgBouncer releases can also enable protocol-level prepared statement
  support with `max_prepared_statements`, but that is not enabled by this
  compose service and must be matched with a PgBouncer version that supports
  it.
- **Connection sizing:** each API process opens up to its SQLAlchemy pool
  (`pool_size=10`, `max_overflow=20`) per active engine. Set
  `PGBOUNCER_MAX_CLIENT_CONN` above the expected total application connections
  and `PGBOUNCER_DEFAULT_POOL_SIZE` to match Postgres capacity.

### Validating compose changes

```bash
docker compose config -q
# or, with the optional profile explicit:
docker compose --profile pooling config -q
```

In environments without Docker, the compose file can still be parsed as YAML
(see the evidence record for this feature).
