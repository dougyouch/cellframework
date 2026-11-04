# Tenant isolation

This library is one layer of tenant isolation. It does not make a system HIPAA compliant
or compliant with any other regime. Compliance is a program covering people, process and
infrastructure; this page lists which technical risks the library closes and which it
leaves to you.

## What the library enforces

| Risk | Safeguard | Failure |
|---|---|---|
| A request is served from the wrong tenant's cell | `CellAuthorizer` (required by `install_cells`): the authenticated caller must belong to the resolved cell. `ClaimMatchesCell` compares a verified token claim to the cell id. Selecting a cell from a subdomain or slug is not authorization. | 403 |
| Code switches to another cell mid-request | `cell_scope` refuses to enter a different cell while one is active | `CrossCellAccessError`, 500 |
| Code opens another cell's session or client | `CellContext.db_session(name)` and `.client()` refuse inside another cell's scope, for every database the cell binds | `CrossCellAccessError`, 500 |
| A second database is used without the cell's protections | A cell's extra databases are opened only by `db_session(name)`, so they get the cell-bound session, the tenant guard and their own bulkhead. `client(name)` refuses a database, so no raw engine reaches application code. | `WrongResourceAccessError`, 500 |
| A session from one cell is used by code serving another | `CellBoundSession` checks its cell on every statement and flush, so a session kept in a global or passed across scopes fails on first use | `CrossCellAccessError`, 500 |
| A lookup uses the wrong pool | A pool is never handed out if the resource asking for it has different connection details (URL, region, options) than the one that built it. Two resources with one id but different databases cannot share. | `PoolIdentityConflictError`, 500 |
| A tenant is not found, or is found twice | No default cell. An unknown key is a 404; a key held by two cells is `AmbiguousCellError`; a failed probe with no match is raised, not treated as "not found". | 404 / 500 |
| One tenant reads or writes another tenant's rows in a shared database | Models that hold tenant data use the `TenantOwned` mixin. Every ORM select, update and delete on them is filtered to the active `tenant_scope`; a row for another tenant is refused at flush; no tenant scope means no access; bulk inserts are refused because they skip the row check. Outside the ORM nothing is filtered (see below). | `CrossTenantAccessError` / `TenantScopeRequiredError`, 500 |
| Raw SQL or a reporting query reads or writes another tenant's rows (PostgreSQL) | Row-level security. `row_level_security_statements` makes the database compare each row's `tenant_id` with a transaction-local setting, which `CellBoundSession` sets from the active `tenant_scope` for any cell with `tenant_setting`. It applies to every statement from the application role, including `text()` and Core. No tenant in scope matches no rows. Superusers, `BYPASSRLS` roles and (without `FORCE`) table owners ignore it, so run the application as a plain role. | the database refuses the write; reads return no rows |
| A search reaches another tenant's documents (Elasticsearch) | A filtered alias per tenant (`ensure_tenant_alias`) makes the cluster apply the tenant filter to every search and count. `TenantSearch` only addresses the active tenant's alias, stamps documents with the tenant, prefixes ids with it so two tenants' ids never collide, writes with `require_alias` so an unprovisioned tenant cannot create a stray unfiltered index, and checks a document read by id. Bulk, update, scan and delete-by-query all go through the alias; updates take a partial document only, so no script can rewrite the tenant field, and a bulk batch is checked whole before it is sent. Alias names need lowercase tenant ids. A query built from client input can still read other documents through a `terms` lookup or `more_like_this`, so build queries in your code. | `CrossTenantAccessError` / `TenantScopeRequiredError`, 500; an unprovisioned tenant gets an Elasticsearch error |
| Data crosses the network unencrypted | `PoolManager` requires encryption by default. Each resource kind says how it can tell: https for Elasticsearch, TLS parameters in a database URL, https or real AWS for SQS. A kind that cannot say is refused. File databases are exempt. | `InsecureTransportError`, 500 |
| An access decision leaves no record | Every cell access, tenant access, denial and blocked attempt becomes an `AuditEvent` (time, action, outcome, actor, cell, tenant, method, route template) sent to a `CellAuditor`. The request waits for the record, and if the sink fails the request fails. The trail holds ids and the route template (`/patients/{id}`), never the concrete path, query string or body. | n/a (500 if the sink fails) |
| Tenants' cache keys, files or object keys collide or can be forged | Tenant and cell ids must be safe identifiers (no `/`, `:`, `..`). `TenantCache`, `tenant_key` and `tenant_path` put the active tenant in every key and folder and refuse to run without one. Audit files are laid out `tenant_id=<id>/date=<day>/`. | `UnsafeIdentifierError`, `TenantScopeRequiredError` |
| Credentials appear in logs or tracebacks | `ResourceSpec.url` and `.options` are excluded from `repr()`; error messages carry resource ids, never connection details | none |

Every block is logged with the cells involved and the request path before the response
goes out. Outside any cell scope (admin tooling, the resolvers themselves) nothing is
blocked: a script that has to touch several cells does so by not entering a scope.

## What you still have to do

The library cannot cover these. Several are HIPAA technical or administrative safeguards.

- **Business associate agreements** with every vendor that stores or processes the data
  (AWS, Elastic, and any SaaS in the path).
- **Row-level security on every database.** `row_level_security_statements` is applied per
  database. A cell's second database has the ORM tenant guard but no policies until you run the
  statements against it too.
- **Tenants that share a database.** The tenant guard covers the SQLAlchemy ORM only.
  On PostgreSQL, add row-level security (above) so raw SQL and Core statements are covered
  as well. Without it, and on MySQL, which has none, raw SQL and tables without a mapped
  class are not filtered, so scope those yourself with a tenant filter. The guard is only as good as the models: a table that holds tenant
  data and lacks `TenantOwned` is unprotected. The tenant id must come from the verified
  token (`install_tenants(app, StateKey("tenant_id"))`), never from the request. For the
  strongest separation use separate databases per tenant or database-level row security
  (for example PostgreSQL row-level security), which the guard complements but does not
  replace. The tenant is set when a transaction begins, so enter `tenant_scope` before the first
  statement; a transaction that began outside a scope matches no rows.
- **Encryption.** In transit the library refuses plaintext connections, but it can only
  read the URL: it cannot tell that a driver verifies certificates, so configure
  certificate verification in the URL or driver. At rest (KMS, storage encryption) is
  yours.
- **Secrets.** Write `${secret:NAME}` in a resource and give the `PoolManager` a
  `SecretResolver` (`AwsSecretsManagerResolver` or your own), so no password sits in a cell
  definition or a log. Rotate in the store and restart the processes: a running pool keeps the
  credentials it was built with, and nothing refreshes them. Restrict who can read the secrets.
- **Audit controls.** The library records who reached which cell and tenant through which
  route, and what was decided. It does not know which records a handler read. Record that
  in your own code. `LoggingAuditor` writes JSON lines to the `cells.audit` logger; for a
  real trail, implement `CellAuditor` over a durable, append-only store, restrict who can
  alter it, and set a retention period. Choose the sink deliberately (`DatabaseAuditor`, `DynamoDbAuditor`, `JsonlFileAuditor` with `AuditArchiver` to S3, or several with `CompositeAuditor`) and give the application insert-only access to it.
- **Identity and access management**, including what sits behind `request.state`: the
  claim `ClaimMatchesCell` reads must come from a verified token.
- **Logging hygiene.** Do not log request bodies or query parameters that can hold patient
  data.
- **Retention, backup, deletion, breach response** and the rest of the administrative
  safeguards.

Have your security and compliance team review the deployment, not just this repo.

## Background work (DBOS)

DBOS persists workflow inputs, step results and errors in its system database. If that
database were shared, it would hold data from every cell. So each cell has its own system
database, declared as a `dbos` resource, and its own worker process; DBOS allows one
instance per process, so one worker per cell is the model, not a limitation to work around.

| Risk | Safeguard |
|---|---|
| A worker is pointed at another cell's workflow state | `cell_dbos_config(app_name, cell)` takes the system database from the cell's own `dbos` resource |
| A workflow runs for, or resumes under, the wrong cell | `CellWorkflows` workflows take the cell id first, refuse any id but the worker's cell (`CrossCellAccessError`), re-resolve the cell and run inside `cell_scope`, including when DBOS re-runs the workflow after a crash |
| Work is queued into the wrong cell | `CellEnqueuer` uses the client for the cell in hand, and tags the workflow with a `cell_id` attribute |
| A workflow runs with nothing recording it | `CellWorkflows` records every run and every refused cross-cell attempt (and a re-run after recovery), with the user passed to `CellEnqueuer.enqueue(actor=...)`; the workflow does not start if the record cannot be written |
| The system database is reached unencrypted | the `dbos` kind goes through the same encryption requirement |

What remains yours: pass identifiers into workflows, not records, because DBOS stores
arguments and results in plain form in that database; read the data inside the workflow
through the cell's own resources. Do not turn on DBOS Conductor with workflow data
unless it is covered by your agreements (it has a metadata-only mode). Workflows that
touch a shared database must enter `tenant_scope` themselves. SQLite is a development
and test system database; use PostgreSQL in production.
