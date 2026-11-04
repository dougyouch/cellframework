# Architecture

This page explains how cellframework fits together: what a cell is, what happens to a request,
how connection pools are shared and limited, and which part of the code stops which mistake.
For the list of risks and what remains your responsibility, see [isolation.md](isolation.md).
For how to run it in production, see [best-practices.md](best-practices.md).
For usage, see the [README](../README.md).

## Concepts

- A **cell** is the set of resources (a database, an Elasticsearch cluster, an SQS queue, a
  DBOS system database) that a group of tenants uses. A `Cell` is an id, a region, a
  concurrency limit, a map of resource type to `ResourceSpec`, and optionally a
  `tenant_setting` that says its PostgreSQL database enforces row-level security.
- A **resource** is one connection target. Several cells may point at the same resource, and
  they then share one pool.
- A **tenant** is a customer. Many tenants can live in one cell, and a cell's database can hold
  rows for all of them.
- The **control plane** is whatever you use to map a key (a subdomain, a slug, a token claim)
  to a cell. The library defines the interfaces and ships no storage for it.

One shared web fleet serves every request. Each request is resolved to a cell, and everything
the request touches comes from that cell. Background work runs in per-cell worker processes.

```mermaid
flowchart LR
    client(["Client"]) --> fleet

    subgraph fleet["Shared web fleet: FastAPI"]
        direction TB
        resolve["Resolve cell"]
        authz["Authorize caller"]
        scope["cell_scope and tenant_scope"]
        resolve --> authz --> scope
    end

    cp[("Control plane: key to cell")]
    resolve -. "CellResolver" .-> cp

    subgraph a["Cell A"]
        dbA[("Database A")]
        sqsA["SQS queue A"]
        wA["DBOS worker A"]
    end
    subgraph b["Cell B"]
        dbB[("Database B")]
        wB["DBOS worker B"]
    end
    es[("Elasticsearch, shared")]

    scope --> dbA
    scope --> dbB
    scope --> sqsA
    scope --> es
    wA --> dbA
    wB --> dbB
    fleet -. "enqueue" .-> wA
    fleet -. "enqueue" .-> wB
```

Cell A and Cell B use different databases and share one Elasticsearch cluster, so the cluster has
a single pool.

## A request, step by step

`install_cells(app, runtime, key_extractor, authorizer)` stores the pieces on the app. A route
asks for `Depends(get_cell_context)` (or `get_tenant_context` when a database holds several
tenants), and the dependency does the work below.

```mermaid
sequenceDiagram
    autonumber
    participant C as Client
    participant D as get_cell_context
    participant K as CellKeyExtractor
    participant R as CellResolver
    participant Z as CellAuthorizer
    participant A as CellAuditor
    participant H as Route handler
    participant X as CellContext
    participant P as PoolManager

    C->>D: HTTP request
    D->>K: extract key from request
    K-->>D: key, or none (401)
    D->>R: resolve(key)
    R-->>D: Cell, or not found (404), or ambiguous (500)
    D->>Z: authorize(request, cell)
    Z-->>D: ok, or refused (403)
    D->>A: record cell_access, allowed
    D->>D: enter cell_scope(cell)
    D-->>H: CellContext
    H->>X: db_session(name)
    X->>X: ensure active cell matches
    X->>X: take a bulkhead slot (503 if none)
    X->>P: client(cell.resource(name))
    P-->>X: shared engine
    X-->>H: CellBoundSession
    H-->>C: response
```

1. The **key extractor** (`StateKey`, `SubdomainKey`, or your own) pulls a key from the request.
   No key is a 401.
2. The **resolver** turns the key into a `Cell`. Resolvers compose; see
   [Choosing a cell](#choosing-a-cell).
3. The **authorizer** checks the authenticated caller may use that cell. There is no default,
   because selecting a cell from a subdomain is routing, not authorization. `ClaimMatchesCell`
   compares a verified token claim to the cell id.
4. An **audit event** records the decision. The request waits for the sink to accept it, and
   fails if the sink does.
5. `cell_scope` marks the task as working for this cell. From here on, touching another cell
   raises `CrossCellAccessError`.
6. `get_tenant_context` additionally reads the tenant key (from the verified token), records a
   `tenant_access` event, and enters `tenant_scope`. For a cell with a `tenant_setting`, each
   transaction then tells PostgreSQL the active tenant (see [Isolation layers](#isolation-layers)).
7. The handler uses `CellContext.db_session(name)` for a database (the primary is `db`; a cell
   may bind others, such as `reporting`) or `.client(name)` for anything else. `.client` refuses
   a database. Application code never sees a connection URL.

Every refusal is logged and turned into a response by the registered error handlers: 401 no
key, 403 not allowed, 404 unknown cell, 503 cell saturated (with `Retry-After`), 500 for an
isolation violation or an ambiguous cell. A violation never returns data.

## Choosing a cell

How a key becomes a cell is the part groups most often want to change, so it sits behind one
small protocol: `CellResolver.resolve(key) -> Cell`.

```mermaid
flowchart TB
    cached["CachedResolver: TTL cache"]
    cached --> inner{{"wraps any CellResolver"}}

    inner --> store["StoreResolver: key is a cell id, read from a CellStore"]
    inner --> dir["DirectoryResolver: TenantDirectory maps tenant key to cell id"]
    inner --> probe["ProbingResolver: ask every cell whether it holds the key"]

    dir --> store
    probe --> catalog["CellCatalog: lists the cells"]
    probe --> probefn["CellProbe: your function, for example a slug lookup"]
```

- **Store**: the key is the cell id, for example from a token claim.
- **Directory**: the control plane holds a table of tenant to cell.
- **Probing**: no central table exists. Each cell's own database is asked whether it has the
  slug. All cells are probed concurrently, a match in two cells is `AmbiguousCellError`, and a
  probe that fails with no match elsewhere is raised, never treated as "not found".
- **Cached** goes in front of any of them so the control plane stays off the hot path.

You implement `CellStore`, `TenantDirectory`, `CellCatalog` or `CellProbe` for your own storage.

## Pools and bulkheads

Two ideas keep cells from starving each other while still sharing connections.

```mermaid
flowchart LR
    subgraph cells["Cells"]
        c1["Cell 1: limit 5"]
        c2["Cell 2: limit 5"]
        c3["Cell 3: limit 5"]
    end
    subgraph bh["Bulkheads: one semaphore per cell and database"]
        s1["slots 1"]
        s2["slots 2"]
        s3["slots 3"]
    end
    subgraph pm["PoolManager: one pool per resource"]
        p1[("Pool: database X")]
        p2[("Pool: database Y")]
    end
    c1 --> s1 --> p1
    c2 --> s2 --> p1
    c3 --> s3 --> p2
```

- **Shared pools.** `PoolManager` keeps one client per resource, keyed by the kind's
  `pool_key`. Cells 1 and 2 both point at database X, so they share one pool.
- **Bulkheads.** Each cell has its own concurrency limit for each database, in front of the
  shared pool. A busy cell queues against its own limit and cannot drain the pool the others
  use, and a busy `reporting` database cannot use up the slots of the cell's primary. When no
  slot is free within the timeout, the request is a 503.
- **Nested sessions.** Opening a second `db_session()` on a database already held raises
  `NestedSessionError`, because that is how a pool deadlocks itself.
- **Identity check.** A pool is only handed to a resource whose connection details (the
  `identity`) match the ones that built it. Two resources with one id but different databases
  raise `PoolIdentityConflictError` and are never merged.
- **Required encryption.** Before a pool is built, the resource kind says whether the
  connection is encrypted. A kind that cannot say is refused (`InsecureTransportError`).
- **Secrets.** `${secret:NAME}` tokens in a spec are filled by a `SecretResolver` when the
  client is built. Pools are compared by the unresolved references, so a secret's value is
  never hashed or stored on a spec. They are read once, when a pool is built, so rotating one
  means restarting the processes.

`ResourceKind` is the adapter for a type of resource: `DB_KIND`, `ES_KIND`, `SQS_KIND` and
`DBOS_KIND` ship with the library, and you add your own by implementing the protocol.

## Isolation layers

A request passes several independent checks, so one mistake does not become a leak. The layers
are listed in the order a request meets them.

```mermaid
flowchart TB
    req["Request"] --> L1
    L1["Layer 1: CellAuthorizer: caller belongs to the resolved cell"]
    L1 --> L2["Layer 2: cell_scope: refuses to enter another cell"]
    L2 --> L3["Layer 3: CellContext: refuses sessions and clients for another cell"]
    L3 --> L4["Layer 4: CellBoundSession: checks its cell on every statement and flush"]
    L4 --> L5["Layer 5: tenant_scope and TenantOwned: filter reads, refuse foreign rows"]
    L5 --> L6["Layer 6: PostgreSQL row-level security and Elasticsearch tenant aliases"]
    L6 --> L7["Layer 7: Keys and paths: tenant id in every cache key, file and object path"]
    L7 --> data[("Cell resources")]

    audit["Audit events: every decision at every layer"]
    L1 -.-> audit
    L2 -.-> audit
    L5 -.-> audit
```

| Layer | Catches | Where |
|---|---|---|
| Authorizer | a valid caller reaching a cell that is not theirs | `cells/web/cell_authorizer.py` |
| `cell_scope` | code switching cells mid-request | `cells/context/cell_scope.py` |
| `CellContext` | a handler opening another cell's session or client | `cells/context/cell_context.py` |
| `CellBoundSession` | a session kept in a global or passed across scopes | `cells/context/cell_bound_session.py` |
| Tenant guard | one tenant reading or writing another's rows in a shared database | `cells/context/tenant_guard.py`, `tenant_owned.py`, `active_tenant.py` |
| Row-level security (PostgreSQL) | raw SQL and Core statements that bypass the ORM guard | `cells/rls/`, `cells/context/tenant_setting_listener.py` |
| Tenant alias (Elasticsearch) | searches and counts that would see other tenants' documents | `cells/search/` |
| Safe identifiers | ids that would forge a key or escape a folder | `cells/tenancy/` |

Row-level security (layer 6) is the database enforcing the same rule the ORM guard (layer 5)
applies in Python. At the start of each transaction `CellBoundSession` runs
`set_config('app.tenant_id', <tenant>, true)`, a transaction-local setting, and policies
generated by `row_level_security_statements` compare each row's `tenant_id` with it. A
transaction with no tenant matches no rows. It only protects when the application connects
as a role that is neither a superuser nor the table owner, and only on PostgreSQL.

Three limits to keep in mind. Without row-level security, and on MySQL, the tenant guard
covers the SQLAlchemy ORM only: raw SQL and Core statements on unmapped tables are not
filtered. Elasticsearch is covered only through `TenantSearch` and a filtered alias per tenant
(`cells/search/`): the cluster applies the filter to searches, counts and deletes by query, and
`TenantSearch` adds what an alias does not (document stamping, tenant-prefixed ids, a check on
reads by id, partial-only updates, whole-batch checks on bulk loads). The raw client
is unfiltered. And
`CellContext.client(...)` for non-database resources checks the cell but not the tenant. These
are called out in [isolation.md](isolation.md), with what to do about them.

Outside any scope (admin tooling, the resolvers themselves) nothing is blocked, so a script that
must touch several cells does so by not entering a scope.

## Audit

Every cell access, tenant access, denial and blocked attempt becomes an `AuditEvent`: time,
action, outcome (`allowed`, `denied`, `blocked`), actor, cell, tenant, method and route
template. The record holds ids and the route template, never the concrete path, query string
or body.

```mermaid
flowchart LR
    ev["AuditEvent"] --> ra["RequestAuditor and CellWorkflows"]
    ra --> sink{{"CellAuditor: your choice of sink"}}
    sink --> log["LoggingAuditor: logger cells.audit"]
    sink --> file["JsonlFileAuditor: tenant_id=ID/date=DAY/*.jsonl"]
    sink --> ddb["DynamoDbAuditor"]
    sink --> db["DatabaseAuditor: audit_events table"]
    sink --> comp["CompositeAuditor: several at once"]
    file --> arch["AuditArchiver"] --> obj["ObjectStore, for example S3 with KMS"]
```

`CellAuditor` is a one-method async protocol. The sink fails closed: if it cannot accept the
event, the request or workflow fails rather than proceeding unrecorded. Pick a sink that
suits your retention and access rules, and give the application insert-only access to it.

## Background work

DBOS keeps workflow inputs, step results and errors in a system database. If one database were
shared by all cells it would hold every cell's data, so each cell gets its own system database
(a `dbos` resource) and its own worker process. DBOS allows one instance per process, so one
worker per cell is the design.

```mermaid
sequenceDiagram
    autonumber
    participant H as Web handler
    participant E as CellEnqueuer
    participant S as Cell system database
    participant W as Worker for that cell
    participant F as CellWorkflows
    participant A as CellAuditor

    H->>E: enqueue(context, name, ids, actor)
    E->>S: DBOSClient for this cell writes the workflow
    W->>S: picks up the queued workflow
    W->>F: run(cell_id, ids)
    F->>F: cell_id equals this worker's cell? else blocked
    F->>A: record workflow_run
    F->>F: resolve cell again, enter cell_scope
    F->>W: workflow function receives CellContext
```

- A workflow takes the cell id as its first argument and refuses any id but its worker's cell.
  When DBOS re-runs a workflow after a crash there is no request, so the cell is resolved again
  from the stored id before the function runs.
- Workflows are registered under an explicit name, and that name is what callers enqueue.
- Pass ids, not records. DBOS stores arguments and results in plain form.
- Workflows that use a database holding several tenants must enter `tenant_scope` themselves.

## Tenant-named keys, files and caches

The library carries one rule into everything it writes: the tenant is part of the name.

- `namespaced_key` and `tenant_key` build keys such as `tenant:<id>:<name>`.
- `namespaced_path` and `tenant_path` build folders such as `tenant_id=<id>/...`, after
  checking the id with `ensure_safe_identifier`.
- `TenantCache` wraps any `CacheBackend` (three async methods; an in-memory one ships, and a
  Redis or memcached adapter is yours to write) so every key carries the active tenant, and
  refuses to run outside a `tenant_scope`.

## Where things live

| Path | Role |
|---|---|
| `cells/runtime.py` | `CellRuntime`, the composition root: resolver, pools and bulkheads |
| `cells/model/` | `Cell` and `ResourceSpec` |
| `cells/resolvers/` | resolvers and the protocols you implement for your storage |
| `cells/pools/` | `PoolManager`, `Bulkheads`, `ResourceKind` and the shipped kinds |
| `cells/context/` | `CellContext`, the scopes, the bound session, the tenant guard |
| `cells/web/` | key extractors, authorizers, FastAPI dependencies, error handlers |
| `cells/audit/` | events, the `CellAuditor` protocol and the sinks |
| `cells/secrets/` | `SecretResolver` and its adapters |
| `cells/rls/` | policy statements, the table finder and the setting name for row-level security |
| `cells/search/` | Elasticsearch tenant aliases and `TenantSearch` |
| `cells/tenancy/`, `cells/cache/` | safe identifiers, tenant keys and paths, `TenantCache` |
| `cells/workflows/` | DBOS integration |
| `cells/aws/` | a shared factory for AWS clients |

The pattern throughout is a small protocol at each point where the library meets something
you may want to change (storage for the control plane, a kind of resource, an audit sink, a
secret store, a cache). The library supplies a few implementations and every one is replaceable.
