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
- **Bulkheads:** a per-cell, per-database concurrency cap in front of the shared pool, so one
  busy cell cannot drain connections other cells need, and a busy reporting database cannot
  use the slots its primary needs. Waiting past the timeout raises `BulkheadTimeoutError`.
- **Several databases per cell:** a cell can bind more databases under other names, opened
  with `db_session("reporting")`. Each gets the same protections as the primary. See
  [More than one database](#more-than-one-database).
- **Nested-session guard:** opening a second `db_session()` on a database that is already held
  raises `NestedSessionError`. This is the pattern that deadlocks a shared pool. Holding two
  different databases at once is allowed.
- **Region guard:** a `Cell` cannot be bound to a resource in a different region.
- **Cross-tenant guards:** code scoped to one cell cannot open another cell's session or
  client, switch cells mid-request, or reuse another cell's session; a pool is never shared
  by resources that disagree on where it connects; and the authenticated caller must belong
  to the cell. See [docs/isolation.md](docs/isolation.md).
- **Tenant guard:** for databases that hold several tenants, `TenantOwned` models are
  filtered to the active `tenant_scope` and a row for another tenant cannot be written.
- **Row-level security (PostgreSQL):** policies on `TenantOwned` tables make the database
  filter raw SQL by the active tenant too; a cell opts in with `tenant_setting`.
- **Tenant aliases (Elasticsearch):** `TenantSearch` reaches only the active tenant's
  filtered alias and tags documents and ids with the tenant.
- **Encryption required:** a client for an unencrypted connection is refused unless you
  opt out for local development.
- **Secrets by reference:** a resource names `${secret:NAME}` and a `SecretResolver` adapter
  fills it when the client is built, so no password lives in a cell definition.
- **Tenant-scoped keys and paths:** `TenantCache`, `tenant_key` and `tenant_path` put the
  tenant in every cache key and folder, and refuse ids that could escape them.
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

The ORM guard does not see raw SQL. On PostgreSQL, let the database enforce it as well with
row-level security. Generate the policies in a migration, run the application as a non-owner
role, and tell the cell which setting carries the tenant:

```python
from cells import DEFAULT_TENANT_SETTING, row_level_security_statements, tenant_owned_tables

for statement in row_level_security_statements(
    tenant_owned_tables(Base.registry), setting=DEFAULT_TENANT_SETTING
):
    connection.execute(text(statement))  # as the migration role

cell = Cell(
    id="cell-a",
    region="us",
    db_concurrency=5,
    resources={...},
    tenant_setting=DEFAULT_TENANT_SETTING,
)
```

Each transaction in that cell then sets `app.tenant_id` from the active `tenant_scope`, and
PostgreSQL hides and refuses other tenants' rows even for `text()` SQL. MySQL has no
equivalent. See [docs/best-practices.md](docs/best-practices.md) for the role setup and
[docs/isolation.md](docs/isolation.md) for what is and is not covered.

Elasticsearch gets a filtered alias per tenant, so the cluster itself applies the tenant
filter. Provision the alias when a tenant is created, then search through `TenantSearch`:

```python
from cells import TenantSearch, ensure_tenant_alias, tenant_field_mapping

# admin step: map the tenant field as a keyword, then one alias per tenant ("visits.acme")
await es.indices.create(index="visits", mappings={"properties": tenant_field_mapping()})
await ensure_tenant_alias(es, "visits", "acme", routing=True)

# request path: reaches only the active tenant's alias
visits = TenantSearch(await ctx.client("es"), "visits")
await visits.index_document({"note": "follow-up"}, doc_id="1")  # stamped, id "tenant:acme:1"
hits = await visits.search(query={"match": {"note": "follow-up"}})

await visits.update_document("1", {"note": "done"})  # partial document, never a script
await visits.bulk_index([("2", {"note": "a"}), ("3", {"note": "b"})])  # raises if items fail
async for hit in visits.scan(size=500):  # every hit, for exports and jobs
    ...
await visits.delete_by_query(query={"match_all": {}})  # only this tenant's documents
```

A filtered alias filters searches only, so `TenantSearch` also stamps each document with its
tenant, prefixes document ids with it, refuses to create a stray index for a tenant without an
alias, and checks a document read by id. Updates take a partial document and there is no
update-by-query, so nothing can rewrite the tenant field. Build queries in your code: a query
from a client could use a `terms` lookup or `more_like_this` to read documents in another index,
which no alias filter stops. The raw client from `ctx.client("es")` is unfiltered: keep it on
admin paths. Tenant ids must be lowercase to name an alias.

## More than one database

A cell's primary database is the resource named `db`. Bind more under other names and open
them by name:

```python
cell = Cell(
    id="cell-a",
    region="us",
    db_concurrency=5,
    resources={"db": primary, "reporting": reporting},  # both ResourceSpec(type="db", ...)
)

async with ctx.db_session() as session:  # primary
    ...
async with ctx.db_session("reporting") as session:  # second database
    ...
```

Every database is reached through the cell. Each session is bound to its cell, the tenant guard
applies, and each database has its own `db_concurrency` limit. Row-level security is set up per
database: run `row_level_security_statements` against each one. `ctx.client(name)` refuses
database resources with `WrongResourceAccessError`, so a raw engine is never handed to
application code, and `db_session(name)` refuses a resource that is not a database.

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

## Secrets

Put `${secret:NAME}` in a resource's `url` or in a string in its `options`, and give the
`PoolManager` a `SecretResolver`:

```python
ResourceSpec(
    id="db-1",
    type="db",
    region="us",
    options={...},
    url="postgresql+asyncpg://app:${secret:prod/db#password}@db.example/app?ssl=require",
)

pools = PoolManager(
    kinds, secrets=AwsSecretsManagerResolver(secrets_manager_client_factory("us-east-1", None))
)
```

| Resolver | Reads from |
|---|---|
| `EnvSecretResolver` | environment variables |
| `AwsSecretsManagerResolver` | AWS Secrets Manager; `name` is the whole secret, `name#key` one key of a JSON secret |

The value is fetched when a client is built, used for the encryption check and the
driver, and never stored on the spec or hashed. Pools are compared by the references, so a
rotated secret does not look like a different resource. A spec that holds a reference and no
resolver is refused. Secrets are read once, when a pool is built, and a running pool keeps
the credentials it was built with. Rotation is by restart, by design: add the new credential,
roll every web and worker process, then retire the old one. Nothing polls the secret store, so
there is no background refresh to fail or to race with requests.

## Audit events

`install_cells` logs events as JSON lines on the `cells.audit` logger. To keep them somewhere
durable and record who made each request, implement `CellAuditor` and install it:

```python
class QueueAuditor:
    async def record(self, event: AuditEvent) -> None:
        await queue.send(event.model_dump_json())


install_audit(app, QueueAuditor(), actor=StateKey("user_id"))  # user from the verified token
```

Where events go is an adapter. Pick one, or several with `CompositeAuditor`:

| Auditor | Stores events in |
|---|---|
| `LoggingAuditor` (default) | the `cells.audit` logger, as JSON lines |
| `JsonlFileAuditor(root, instance_id)` | `tenant_id=<id>/date=<day>/audit-<instance>.jsonl` files; `AuditArchiver` uploads finished days to an `ObjectStore` (`S3ObjectStore`, KMS-encrypted) and deletes the local copy after the upload succeeds |
| `DynamoDbAuditor(client_factory, table)` | one item per event, partition key `tenant:<id>:audit`, write-once |
| `DatabaseAuditor(pools, resource)` | an `audit_events` table in any database you bind as a `ResourceSpec`, separate from the cells' data |
| `CompositeAuditor([...])` | all of the above; a failure in any one fails the request |

The AWS adapters take a client factory (`aws_client_factory("dynamodb", region, None)`), so
tests hand them a fake. Needs the `aws` extra. Workflows are audited too: `CellWorkflows`
takes an auditor and records every run, with the user passed to
`CellEnqueuer.enqueue(..., actor=...)`.

An `AuditEvent` has the time, action (`cell_access`, `tenant_access`, `cell_forbidden`,
`cross_cell_access` and so on), outcome (`allowed`, `denied`, `blocked`), actor, cell,
tenant, method and route template. It holds ids and `/patients/{id}`, never the concrete
path, query string or body. The request waits for `record`, and if it raises the request
fails.

## Tenant-scoped keys, files and caches

Ids that end up in a key or a path are validated (letters, digits, `_`, `.`, `-`; no `/`, `:`
or `..`), at `tenant_scope()` and on `Cell.id`, so one tenant's id cannot name another's
folder or key.

```python
with tenant_scope("acme"):
    tenant_key("profile")  # "tenant:acme:profile"
    tenant_path("exports")  # tenant_id=acme/exports
    cache = TenantCache(redis_backend)  # any CacheBackend: get, set, delete
    await cache.set("profile", data, ttl_seconds=60)  # stored as tenant:acme:profile
```

`TenantCache` cannot be used outside a tenant scope. Implement `CacheBackend` over Redis or
memcached in a few lines; `MemoryCacheBackend` is there for tests. See the project skill
`.claude/skills/cellframework-tenancy` for the rules to follow in code.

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

For how the pieces fit together, with diagrams of the request path, pools, isolation layers,
audit and background work, see [docs/architecture.md](docs/architecture.md). For how to run a
service built on it (secrets, roles, workers, a production checklist), see
[docs/best-practices.md](docs/best-practices.md). Planned work and known gaps are in
[docs/improvements.md](docs/improvements.md).

| Path | Role |
|---|---|
| `cells/model/` | `Cell` and `ResourceSpec` |
| `cells/resolvers/` | the resolvers above, `CellStore`, `TenantDirectory`, `CellCatalog` |
| `cells/pools/` | `PoolManager`, `ResourceKind`, `Bulkheads`, and the db, es and sqs kinds |
| `cells/context/` | `CellContext` and `cell_scope` |
| `cells/web/` | key extractors, FastAPI dependencies, error handlers, `install_cells` |
| `cells/audit/` | `AuditEvent`, `CellAuditor` and the file, S3, DynamoDB, database and composite auditors |
| `cells/secrets/` | `SecretResolver` and the environment and AWS Secrets Manager adapters |
| `cells/search/` | Elasticsearch tenant aliases: `ensure_tenant_alias`, `TenantSearch`, field mapping |
| `cells/rls/` | PostgreSQL row-level security: policy statements, table finder, setting name |
| `cells/tenancy/`, `cells/cache/` | safe identifiers, tenant keys and paths, `TenantCache` |
| `cells/workflows/` | DBOS: `CellWorkflows`, `CellEnqueuer`, `DBOS_KIND`, `cell_dbos_config` |
| `cells/runtime.py` | `CellRuntime`, the composition root |

## Not included

- A `CellStore`, `TenantDirectory` or `CellCatalog` for any particular database
- Audit of which records a handler read
- Idle pool eviction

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
slug across real databases, the tenant guard and per-cell DBOS state on PostgreSQL, audit rows in PostgreSQL, shared Elasticsearch and SQS clients, and request
routing through FastAPI.

The services listen on ports 3307 (MySQL), 5433 (PostgreSQL), 9201 and 9325. Override the connections with
`CELLS_TEST_MYSQL_HOST`, `CELLS_TEST_MYSQL_PORT`, `CELLS_TEST_MYSQL_PASSWORD`, `CELLS_TEST_PG_HOST`, `CELLS_TEST_PG_PORT`, `CELLS_TEST_PG_PASSWORD`,
`CELLS_TEST_ES_URL` and `CELLS_TEST_SQS_ENDPOINT`.

## License

MIT. See [LICENSE](LICENSE).
