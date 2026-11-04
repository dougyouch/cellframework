# Best practices

How to run a service built on cellframework: how to lay out cells, store secrets, set up the
database, run background work and prepare for production. This is guidance, not a guarantee.
The library is one layer of tenant isolation; it does not make a system HIPAA compliant or
compliant with any other regime. See [isolation.md](isolation.md) for what it enforces and what
it leaves to you, and [architecture.md](architecture.md) for how it works.

## Principles

1. **Defense in depth.** No single check is trusted. A request passes the authorizer, the
   scopes, the session guard, the ORM tenant guard and, where you can, the database's own
   row-level security. A mistake has to get past all of them to leak data.
2. **Least privilege.** Every process, role and credential can reach only what its job needs.
   A worker for one cell reads one cell's secrets. The application role cannot alter tables.
3. **Name the tenant on everything.** Tables, keys, files, queue messages, indexes and log
   lines say whose they are.
4. **Fail closed.** Nothing in scope means an error or no rows, never "all tenants". The
   library has no default cell and no default authorizer for this reason.
5. **Keep an admin path separate and audited.** Migrations, support tooling and cross-cell
   reports are their own code, run as their own roles, and are logged.

## Laying out cells

- A **cell** is the unit of blast radius. Put tenants together in a cell when they can fail,
  upgrade and be restored together, and apart when they need separate regions, contracts or
  recovery.
- Cells can share a resource. Sharing a database makes the tenants' rows neighbors, which is
  what the ORM guard and row-level security exist for. Sharing an Elasticsearch cluster or a
  queue means tenant scoping must happen in indexes, aliases or message attributes.
- Give a tenant its **own database** when it needs credential-level separation, its own
  backup and restore, or a contractual guarantee that no other tenant's rows sit beside its
  own. This is the strongest isolation and the most work to operate.
- Keep **regions** honest. A `Cell` refuses resources in another region. Run the web fleet,
  workers, secrets and audit sink for a region inside that region's account.

## Secrets

**One set of secrets per resource, never one for everything.**

- A secret belongs to the thing it unlocks. A database password lives with that database, and
  the `${secret:NAME}` reference sits on that resource's spec. Two cells that share a database
  share its secret, which is correct because they share its pool.
- One credential for every resource turns one leak into a breach of every cell. Cells with
  separate resources get separate credentials, each scoped to its own resource.
- Name secrets after what they unlock and where, for example `prod/cell-a/db`, so a reference
  shows which cell and resource it opens. Keep environments and regions in separate secret
  stores or accounts.
- Grant each service an IAM role that can read only the secrets of the cells it serves. The
  web fleet serves every cell and so can read all of them: treat it as the highest-value target
  and keep its role narrow in everything else. A per-cell worker reads only its own cell's
  secrets, so a compromised worker reaches one cell.
- Keep the control plane's own credentials (the database that maps keys to cells) apart from
  every cell's.
- Never put a secret in a cell definition, a log line, a workflow argument or an audit event.
  `ResourceSpec` hides `url` and `options` from `repr()`, and the identity of a pool is hashed
  from the references, not the values.
- **Rotate by restarting everything.** Secrets are read once, when a pool is built, and the
  library never polls the store for changes. That is deliberate: there is no background refresh
  to fail, race with a request or leave half the fleet on the old credential. Create the new
  credential so both work, change the secret, roll every web and worker process (a rolling
  deployment is enough), confirm nothing still uses the old one, then retire it. The old and
  new credentials must both be valid during the roll.
- Use `AwsSecretsManagerResolver` (or your own `SecretResolver`) in production.
  `EnvSecretResolver` suits local development and tests.

## Databases

- Put `tenant_id` on **every** tenant-owned table, including child and join tables, even
  when a parent row implies it. Denormalizing is deliberate: every query can be filtered
  directly and every row can be checked on its own.
- Lead composite indexes and unique keys with `tenant_id`, and include it in foreign keys
  where the database allows, so a child row cannot point at another tenant's parent.
- Use the `TenantOwned` mixin on every model that holds tenant data. A model without it is
  not protected by the ORM guard.
- Do not bulk-insert into tenant tables with `session.execute(insert(Model), [...])`; the
  guard refuses it because it skips the per-row check. Use `session.add()`.

### PostgreSQL: turn on row-level security

The ORM guard does not see raw SQL, Core statements or reporting queries. Row-level security
(RLS) makes PostgreSQL itself refuse them. Use it for any cell whose database holds several
tenants.

1. **Two roles.** A migration role owns the tables and runs DDL. The application role owns
   nothing, is not a superuser and does not have `BYPASSRLS`; superusers, `BYPASSRLS` roles
   and (without `FORCE`) table owners ignore policies.
2. **Generate the policies** in a migration, as the migration role:

   ```python
   from cells import DEFAULT_TENANT_SETTING, row_level_security_statements, tenant_owned_tables

   for statement in row_level_security_statements(
       tenant_owned_tables(Base.registry), setting=DEFAULT_TENANT_SETTING
   ):
       connection.execute(text(statement))
   ```

3. **Grant** `SELECT, INSERT, UPDATE, DELETE` on the tables and `USAGE` on their sequences to
   the application role, and nothing else.
4. **Tell the cell** to set the tenant: `Cell(..., tenant_setting="app.tenant_id")`. A session
   for that cell then runs `set_config('app.tenant_id', <tenant>, true)` when each transaction
   begins, from the active `tenant_scope`.
5. **Test it** the way the library does: as the application role, with raw SQL, and expect
   other tenants' rows to be invisible, forged inserts to fail and no-scope queries to return
   nothing. `tests/integration/test_postgres_rls.py` is a working example.

Things to know:

- The setting is **transaction-local** (`true` as the third argument), so a pooled connection
  never carries one tenant's id into the next request. Do not replace it with a session-level
  `SET`.
- It works with PgBouncer in transaction pooling mode because the setting lives inside the
  transaction. It does not work in statement pooling mode.
- The tenant is set when the transaction **begins**. Enter `tenant_scope` before the first
  statement. A transaction that began outside a scope matches no rows, which is the safe
  failure.
- RLS filters by `tenant_id`; it does not replace the ORM guard, which gives clearer errors
  and stamps new rows. Keep both.
- Policies add a small cost to each query. Keep `tenant_id` indexed, first in composite
  indexes.

### MySQL

MySQL has no row-level security, so a shared MySQL database relies on the ORM guard alone and
raw SQL is unprotected. Either keep raw SQL out of tenant tables behind reviewed repository
code that always filters on `tenant_id`, or give tenants that need hard isolation their own
database. Views that filter on a value read by a stored function are possible but awkward and
not provided by the library.

### Migrations and admin work

Migrations and cross-tenant reports run outside any scope, as an admin role, and are
audited. Application roles never have DDL rights.

## Background work

- Run **one DBOS worker process per cell**, each with its own system database (a `dbos`
  resource). DBOS keeps workflow inputs, results and errors in that database and allows one
  instance per process, so a shared system database would hold every cell's data.
- The web fleet only **enqueues** (`CellEnqueuer`). It never executes workflows.
- Give each worker an IAM role limited to its cell's resources and secrets.
- Scale a cell's throughput with more worker processes that all point at that cell's system
  database. Do not share a worker between cells.
- Pass **ids, not records**, into workflows. DBOS stores arguments and results in plain form.
  Read the data inside the workflow through the cell's own resources, and enter `tenant_scope`
  yourself when the cell's database holds several tenants.
- Register workflows under an explicit name. That name is what callers enqueue and it must
  survive renames.
- Use PostgreSQL for the system database in production. SQLite is for tests.
- If you use DBOS Conductor, use its metadata-only mode unless your agreements cover the data.

## Network and encryption

- Leave `require_encryption` on. Turn it off only for local development services.
- The library can read a URL but cannot see whether the driver verifies certificates.
  Configure full verification (the CA bundle and host name check) in each connection's
  parameters, using your driver's names, and use `https` for Elasticsearch and SQS.
- Encryption at rest (KMS, storage encryption, encrypted backups) is yours to configure.
- Keep databases and search clusters in private networks reachable only from the fleet and
  workers that need them.

## Caches, files, queues and search

- **Caches:** put the tenant in every key or namespace. Use `TenantCache` over your backend;
  implement `CacheBackend` for Redis or memcached. Set a TTL.
- **Files and objects:** `tenant_id=<id>/...` as the first path segment, built with
  `tenant_path`, and no unchecked user-supplied file names. Use a per-tenant temp directory
  and delete it. Bucket policies and KMS keys can be per tenant for stronger separation.
- **Queues:** one queue per cell, and the tenant id in each message. Consumers re-check the
  tenant against the message instead of trusting where it came from.
- **Search:** the ORM guard does not cover Elasticsearch, so use a filtered alias per tenant.
  Create the index with `tenant_field_mapping()` (the tenant field must be a `keyword`, or ids
  with hyphens never match), call `ensure_tenant_alias` when a tenant is provisioned, and
  search through `TenantSearch`, which can only reach the active tenant's alias. A filtered
  alias filters searches only, which is why `TenantSearch` also stamps documents, prefixes ids
  with the tenant and requires the alias on writes. Write every document through it: with
  `routing=True` (one shard per tenant, kept apart from the others' searches) a document
  indexed outside the alias is not found. `TenantSearch` also has `update_document` (partial
  documents only), `bulk_index` (checked whole, and raises `BulkItemsFailedError` because
  Elasticsearch answers 200 when items fail; chunk large loads yourself), `delete_by_query`
  and `scan`, which pages through every hit with a scroll it manages and clears. Use `scan`
  for exports and jobs and `search` with `search_after` for pages a user asks for. Build
  queries in your code: an alias filter does not stop a client-supplied `terms` lookup or
  `more_like_this` from reading another index. Tenant ids must be lowercase to name an alias. Use a
  tenant-restricted Elasticsearch role as well where your license allows. Keep the raw client
  on admin paths.
- **Logs, metrics and traces:** include `cell_id` and `tenant_id` as fields and never the
  request body, query string or any patient data.

## Audit

- Choose the sink to fit your retention and access rules: `DatabaseAuditor`,
  `DynamoDbAuditor`, `JsonlFileAuditor` with `AuditArchiver` to object storage, or several
  with `CompositeAuditor`. `LoggingAuditor` is the default and is not a durable trail.
- Give the application **insert-only** access to the sink and keep the audit store in its own
  account or database where possible, so a compromised service cannot rewrite its own history.
- Set a retention period, and protect archived objects from deletion for that period.
- The sink fails closed: if it cannot record an event, the request or workflow fails. Size and
  monitor the sink as part of the request path.
- The library records who reached which cell and tenant and what was decided. It does not
  know which records a handler read. Record that in your own code.

## The web fleet

- Make web servers **stateless**. Any server can serve any cell, because the cell comes from
  the request.
- Put `CachedResolver` in front of the resolver so the control plane stays off the hot path.
  Pick a TTL you can live with when a tenant moves between cells, and call `invalidate` on a
  move.
- **Size the bulkheads.** Each cell's `db_concurrency` caps its concurrent sessions on each of its
  databases, so a cell with a primary and a `reporting` database can hold that many on each. For cells
  that share a pool, keep the sum of their limits at or below the pool's `pool_size +
  max_overflow`, or cells will contend inside the pool instead of at their own limit. Handle
  the 503 and `Retry-After` response the library returns when a cell is saturated.
- Authenticate and authorize every request. A subdomain, header or slug **selects** a cell;
  it is chosen by the client and proves nothing. `CellAuthorizer` ties the verified caller to
  the cell. Build tenant keys from the verified token (`StateKey`), never from the request.
- Run one health check per dependency, not per tenant.

## Testing

- Every tenant-owned thing gets a **two-tenant test**: tenant A writes, tenant B reads and
  sees nothing, and B cannot write a row that names A.
- Test cross-cell attempts and expect the library's errors, not just empty results.
- Run integration tests against the real database engine you use in production, as the
  application role, not as a superuser. A superuser test passes even when the policy is
  missing.
- Keep tests free of real patient data and real secrets.

## Before production

- [ ] Every cell's resources use encrypted, verified connections; `require_encryption` is on.
- [ ] Secrets come from a secret store, one set per resource, and each service's role reads
      only the secrets it needs.
- [ ] A rotation procedure exists and has been tried: overlap, rolling restart, retire.
- [ ] Every tenant table has `tenant_id`, an index led by it, and the `TenantOwned` mixin.
- [ ] PostgreSQL cells that hold several tenants have RLS, with a non-owner, non-superuser
      application role and the tests above.
- [ ] Cells that hold several tenants in MySQL have a plan for raw SQL, or separate databases.
- [ ] Workers run per cell, with narrow roles, and workflows take ids not records.
- [ ] The audit sink is durable, insert-only for the application, retained, and monitored.
- [ ] Logs hold ids and route templates, not bodies or patient data.
- [ ] Business associate agreements cover every vendor in the path, and your security and
      compliance team has reviewed the deployment.

## Known gaps

These are tracked in [improvements.md](improvements.md) so you can plan around them:

- `TenantSearch` has no update-by-query (a script could rewrite the tenant field), no
  multi-search, and no point-in-time helper.
- Idle pools are not evicted.
- No Redis or memcached `CacheBackend` ships; the protocol is three methods.
- MySQL has no database-level tenant enforcement.
