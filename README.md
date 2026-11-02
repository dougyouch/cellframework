# cellframework

[![CI](https://github.com/dougyouch/cellframework/actions/workflows/ci.yml/badge.svg)](https://github.com/dougyouch/cellframework/actions/workflows/ci.yml)
![Coverage: 100% line and branch, enforced in CI](https://img.shields.io/badge/coverage-100%25-brightgreen)

A small core for cell-based multi-tenancy in FastAPI and SQLAlchemy.

A **cell** is the set of resources a group of tenants uses: a database, a search
cluster, a queue. Web requests are served by one shared fleet. Each request is
resolved to a cell, and the cell decides which resources it touches. Cells may
share resources, so three cells can use one database while each has its own
queue.

## What it does

- **Pluggable cell selection:** two small interfaces decide which cell a request
  belongs to. See [Choosing how a cell is selected](#choosing-how-a-cell-is-selected).
- **Shared pools:** one client or pool per resource, created lazily and safely
  under concurrency. Cells that bind the same resource share it.
- **Bulkheads:** a per-cell concurrency cap in front of the shared pool, so one
  busy cell cannot drain connections other cells need. Waiting past the timeout
  raises `BulkheadTimeoutError`.
- **Nested-session guard:** opening a second `db_session()` while one is held
  raises `NestedSessionError`. This is the pattern that deadlocks a shared pool.
- **Region guard:** a `Cell` cannot be bound to a resource in a different region.
- **Cross-tenant guards:** code scoped to one cell cannot open another cell's session or
  client, switch cells mid-request, or reuse another cell's session; a pool is never shared
  by resources that disagree on where it connects; and the authenticated caller must belong
  to the cell. See [docs/isolation.md](docs/isolation.md).
- **Tenant guard:** for databases that hold several tenants, `TenantOwned` models are
  filtered to the active `tenant_scope` and a row for another tenant cannot be written.
- **Encryption required:** a client for an unencrypted connection is refused unless you
  opt out for local development.
- **Audit events:** every cell access, tenant access, denial and blocked attempt is recorded
  through a pluggable `CellAuditor`; a request fails if its access cannot be recorded.
- **Cell scope:** a context variable so workers and jobs use the same
  `current_cell()` as web requests.
- **Durable work:** DBOS workflows with a system database per cell, run inside the cell's
  scope. See [Background work](#background-work-with-dbos).

## Usage

```python
from fastapi import Depends, FastAPI

from cells import (
    Bulkheads,
    CachedResolver,
    CellContext,
    CellRuntime,
    DB_KIND,
    PoolManager,
    StoreResolver,
)
from cells.pools.es_kind import ES_KIND
from cells.pools.sqs_kind import SQS_KIND
from cells.web.claim_matches_cell import ClaimMatchesCell
from cells.web.dependencies import get_cell_context
from cells.web.install import install_cells
from cells.web.state_key import StateKey

app = FastAPI()
runtime = CellRuntime(
    CachedResolver(StoreResolver(my_cell_store), ttl_seconds=60, max_keys=1000),
    PoolManager({"db": DB_KIND, "es": ES_KIND, "sqs": SQS_KIND}),
    Bulkheads(acquire_timeout_seconds=1.0),
)
install_cells(app, runtime, StateKey("cell_id"), ClaimMatchesCell("cell_id"))


@app.get("/widgets")
async def widgets(ctx: CellContext = Depends(get_cell_context)):
    async with ctx.db_session() as session:
        ...
    search = await ctx.client("es")
    queue = await ctx.client("sqs")
```

Requests that yield no key get a 401, an unknown key a 404, and a caller whose token
does not belong to the resolved cell a 403. `install_cells` has no default authorizer:
you must say how callers are tied to cells. See [docs/isolation.md](docs/isolation.md).

## Choosing how a cell is selected

Selection has two independent parts, so you can change either one.

**1. Which key does a request carry?** A `CellKeyExtractor` reads it from the
request. Any callable taking a `Request` and returning `str | None` works.

| Extractor | Key comes from |
|---|---|
| `StateKey("cell_id")` | `request.state`, set by your auth layer from a verified token claim |
| `SubdomainKey("example.com")` | `acme` in `acme.example.com` |

**2. How does a key become a cell?** A `CellResolver` has one method,
`async resolve(key) -> Cell`, and raises `CellNotFoundError` for an unknown key.

| Resolver | Use it when |
|---|---|
| `StoreResolver(store)` | the key is already a cell id; `store` is your adapter over wherever cells are defined |
| `DirectoryResolver(directory, cells)` | a control-plane tenants table maps a tenant key to a cell id |
| `ProbingResolver(catalog, pools, bulkheads, probe)` | there is no central mapping: ask each cell's own database whether it holds the tenant slug, and the cell that does is the one to use |
| `CachedResolver(inner, ttl_seconds, max_keys)` | wraps any of the above so the lookup stays off the hot path; has `invalidate(key)` |

For the slug-in-each-DB pattern:

```python
async def slug_exists(ctx: CellContext, slug: str) -> bool:
    async with ctx.db_session() as session:
        result = await session.execute(text("SELECT 1 FROM tenants WHERE slug = :s"), {"s": slug})
        return result.first() is not None


resolver = CachedResolver(
    ProbingResolver(StaticCellCatalog(cells), pools, bulkheads, slug_exists),
    ttl_seconds=300,
    max_keys=10_000,
)
install_cells(
    app,
    CellRuntime(resolver, pools, bulkheads),
    SubdomainKey("example.com"),
    ClaimMatchesCell("token_cell"),  # the verified token must name the cell the slug resolved to
)
```

`ProbingResolver` probes every cell concurrently, so always cache it. A slug found
in more than one cell raises `AmbiguousCellError` (a 500, since it is a data
problem). If a probe fails but another cell matched, the match wins and the failure
is logged. If nothing matched and a probe failed, the failure is raised, because
the unreachable cell might be the one that holds the slug.

Write your own resolver by implementing `resolve`. The `Host` header is chosen by the
client, so a subdomain only selects the cell. Authenticate and authorize the caller
against that tenant separately.

Cells whose database holds several tenants mark their models and say how a request names
its tenant:

```python
from cells import TenantOwned
from cells.web.install_tenants import install_tenants
from cells.web.tenant_dependencies import get_tenant_context


class Visit(TenantOwned, Base):  # adds tenant_id
    ...


install_tenants(app, StateKey("tenant_id"))  # from the verified token, never the client


@app.get("/visits")
async def visits(ctx: CellContext = Depends(get_tenant_context)):
    async with ctx.db_session() as session:
        await session.execute(select(Visit))  # only this tenant's rows
```

Raw SQL is not filtered. See [docs/isolation.md](docs/isolation.md).

## Resources

A `ResourceSpec` is one backing resource: `id`, `type`, `region`, `url` and
`options`. Register a `ResourceKind` per type in the `PoolManager`; a kind is an
async `create`, an async `close`, and optionally a `pool_key` that says what a
client is shared by (default: the resource id).

| Type | Kind | Extra | `url` | Required `options` |
|---|---|---|---|---|
| `db` | `DB_KIND` | none | SQLAlchemy async URL | `pool_size`, `max_overflow`, `pool_timeout` |
| `es` | `ES_KIND` | `cells[es]` | Elasticsearch URL | `connections_per_node`, `request_timeout`, `max_retries` |
| `sqs` | `SQS_KIND` | `cells[sqs]` | queue URL | `endpoint_url` (`None` for AWS), `max_pool_connections` |
| `dbos` | `DBOS_KIND` | `cells[dbos]` | DBOS system database URL | `pool_size` |

SQS clients are shared per region and endpoint, not per queue, so many tenants'
queues in one region use one HTTP connection pool. Use the queue URL from
`ctx.cell.resource("sqs").url` in your calls.

`PoolManager` refuses to build a client for an unencrypted connection: `https` for
Elasticsearch, TLS parameters in a database URL, `https` or AWS for SQS. For local
development pass `PoolManager(kinds, require_encryption=False)`. A kind you write must
supply `is_encrypted`, or it is refused.

To add another service, build a `ResourceKind` and register it under its type.

## Audit events

`install_cells` logs events as JSON lines on the `cells.audit` logger. To keep them somewhere
durable and record who made each request, implement `CellAuditor` and install it:

```python
class QueueAuditor:
    async def record(self, event: AuditEvent) -> None:
        await queue.send(event.model_dump_json())


install_audit(app, QueueAuditor(), actor=StateKey("user_id"))  # user from the verified token
```

An `AuditEvent` has the time, action (`cell_access`, `tenant_access`, `cell_forbidden`,
`cross_cell_access` and so on), outcome (`allowed`, `denied`, `blocked`), actor, cell,
tenant, method and route template. It holds ids and `/patients/{id}`, never the concrete
path, query string or body. The request waits for `record`, and if it raises the request
fails.

## Background work with DBOS

DBOS stores workflow arguments and results in its system database, so each cell gets its
own: a `dbos` resource in the cell, and one worker process per cell (DBOS allows one
instance per process). The web fleet enqueues into a cell's database; the cell's worker
runs the work inside the cell's scope.

```python
# worker process for one cell
cell = await runtime.resolver.resolve(CELL_ID)
DBOS(config=cell_dbos_config("billing", cell))
workflows = CellWorkflows(runtime, CELL_ID)


@workflows.workflow("send_statement")
async def send_statement(ctx: CellContext, statement_id: str):  # ids, not records
    async with ctx.db_session() as session:
        ...


DBOS.launch()
await DBOS.register_queue_async("statements")

# web fleet
handle = await CellEnqueuer("statements").enqueue(ctx, "send_statement", statement_id)
```

Register under an explicit name: that is what callers enqueue. SQLite works as a system
database for tests; use PostgreSQL in production.

## Layout

| Path | Role |
|---|---|
| `cells/model/` | `Cell` and `ResourceSpec` |
| `cells/resolvers/` | the resolvers above, `CellStore`, `TenantDirectory`, `CellCatalog` |
| `cells/pools/` | `PoolManager`, `ResourceKind`, `Bulkheads`, and the db, es and sqs kinds |
| `cells/context/` | `CellContext` and `cell_scope` |
| `cells/web/` | key extractors, FastAPI dependencies, error handlers, `install_cells` |
| `cells/workflows/` | DBOS: `CellWorkflows`, `CellEnqueuer`, `DBOS_KIND`, `cell_dbos_config` |
| `cells/runtime.py` | `CellRuntime`, the composition root |

## Not included

- A `CellStore`, `TenantDirectory` or `CellCatalog` for any particular database
- Secret resolution: `ResourceSpec.url` currently holds the connection string
- Audit of background workflows, and of which records a handler read
- Idle pool eviction, or pool replacement when a resource's credentials change
- Per-cell concurrency limits for Elasticsearch and SQS; the bulkhead covers the
  database session

## Development

The project uses [uv](https://docs.astral.sh/uv/).

```
uv sync
uv run pytest
```

### Integration tests

The default run skips tests marked `integration`. They run against real MySQL 8.4,
Elasticsearch 9 and an SQS-compatible server (ElasticMQ), started by Docker
Compose with data in tmpfs:

```
docker compose up -d --wait
uv run pytest -m integration --no-cov
docker compose down
```

They check cell isolation across databases, that cells sharing a resource stay
within its pool size, that the bulkhead keeps a quiet cell fast while a
neighbour saturates the pool (and starves it without one), probing for a tenant
slug across real databases, shared Elasticsearch and SQS clients, and request
routing through FastAPI.

The services listen on ports 3307, 9201 and 9325. Override the connections with
`CELLS_TEST_MYSQL_HOST`, `CELLS_TEST_MYSQL_PORT`, `CELLS_TEST_MYSQL_PASSWORD`,
`CELLS_TEST_ES_URL` and `CELLS_TEST_SQS_ENDPOINT`.

## License

MIT. See [LICENSE](LICENSE).
