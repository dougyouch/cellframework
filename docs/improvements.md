# Improvements

Ideas and known gaps, so they are not lost. Move an item to "Decided against" with the reason
when it is rejected, and delete it when it ships (git history keeps the record). Keep this page
current in the same commit as the change; `CLAUDE.md` says so.

Size is a rough guide: **S** under a day, **M** a few days, **L** a week or more.

## Isolation and security

| Idea | Why | Size |
|---|---|---|
| Check the tenant mapping in `ensure_tenant_alias` | A tenant field mapped as `text` instead of `keyword` makes the alias filter match nothing for ids such as `acme-health`. That fails closed but silently; the call could read the mapping and raise. | S |
| Tenant check on non-database clients | `CellContext.client(...)` for Elasticsearch, SQS and others checks the cell but not the tenant. A tenant-aware wrapper per kind, like `TenantSearch`, would close it. SQS first. | M |
| Enter `tenant_scope` inside workflows | `CellWorkflows` enters `cell_scope` only. Workflows on a shared database must enter `tenant_scope` themselves; the library could take a tenant id and do it, and record it in the audit event. | M |
| Apply row-level security from the library | `row_level_security_statements` only generates SQL. An `apply` helper, or an Alembic recipe, would remove copy-paste and could check the application role is not a superuser, an owner or `BYPASSRLS`. | M |
| Audit which records a handler read | Today the trail records who reached which cell, tenant and route. Read-level audit (record ids, resource) would need a hook in the session and in `TenantSearch`. | L |
| MySQL tenant enforcement | MySQL has no row-level security. Options are views over a function that reads a session variable, or documented separate databases per tenant. Needs a design and a test against the compose MySQL. | L |
| Core-statement guard | The ORM guard ignores Core statements on unmapped tables. A statement-level check for tables that carry `tenant_id` would help cells without row-level security. | M |

## Search

| Idea | Why | Size |
|---|---|---|
| Multi-search and point-in-time helpers | `scan` covers exports. Multi-search and point-in-time with `search_after` give stable user-facing paging. Verify that an alias filter applies to a point in time before relying on it. | M |
| OpenSearch support | Same idea, different client and API details. Worth a kind and a check of alias behavior. | M |

## Operations

| Idea | Why | Size |
|---|---|---|
| Idle pool eviction | Pools are created on first use and live until `close()`. A fleet that serves many cells keeps every pool open. Evict after an idle period. | M |
| Pool and bulkhead metrics | Counts of waiters, timeouts and pool use per cell, exported through a small adapter (for example OpenTelemetry). Log `cell_id` and `tenant_id` as span attributes. | M |
| Moving a tenant between cells | A procedure and helper: copy, switch the directory entry, `CachedResolver.invalidate`, verify, delete. Needs a doc even if there is no code. | L |
| Per-cell rate limits | A noisy tenant in a shared cell can still use the cell's whole concurrency limit. A limit per tenant inside the cell would help. | M |
| Reference stores for the control plane | `CellStore`, `TenantDirectory` and `CellCatalog` have no implementation for any database. A SQLAlchemy version would make the quick start complete. | M |

## Adapters

| Idea | Why | Size |
|---|---|---|
| Redis and memcached `CacheBackend` | The protocol is three methods and only an in-memory backend ships. Namespaces or key prefixes must come from `TenantCache`. | S |
| Integration tests for S3 and DynamoDB | `S3ObjectStore`, `DynamoDbAuditor` and the Secrets Manager resolver are tested with fakes only. Add MinIO and DynamoDB Local to `docker-compose.yml`. | M |
| Other secret stores | Vault, GCP and Azure resolvers behind `SecretResolver`. | S each |
| Other audit sinks | A database sink exists. A queue or stream sink (for example Kinesis) for central collection. | S |

## Project

| Idea | Why | Size |
|---|---|---|
| Release workflow and PyPI publishing | The package builds, but nothing publishes or tags releases. Add a tagged-release workflow, a changelog and trusted publishing. The name `cells` may be taken on PyPI; check before the first release. | M |
| Live coverage badge | The README badge is static. A generated badge needs somewhere to store the number. | S |
| Docs checks in CI | Render the Mermaid diagrams and check that code names in the docs still exist in `cells/`, so documentation cannot drift. | M |
| Synchronous SQLAlchemy support | The library is async only. Some services cannot move yet. | L |

## Decided against

| Idea | Decision |
|---|---|
| Recycling pools when a secret changes | Rotation is by restart, so there is no background refresh to fail or race with requests. Add the new credential, roll every process, retire the old one. See [best-practices.md](best-practices.md). |
| Update-by-query on `TenantSearch` | A script could rewrite the tenant field and move documents between tenants. `update_document` takes partial documents only. |
| One DBOS system database for all cells | DBOS stores workflow inputs and results there, so it would hold every cell's data. Each cell has its own system database and worker. |
| Concurrency limits for Elasticsearch and SQS clients | Both are used over HTTP, so a busy cell does not hold a connection the way an open database session does. The bulkhead covers databases only, one limit per database. |
| A default authorizer or default cell | Both would let a request proceed without a stated rule for who may reach what. The library fails closed. |
