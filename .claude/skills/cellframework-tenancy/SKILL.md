---
name: cellframework-tenancy
description: Rules for writing code in a multi-tenant, HIPAA-sensitive system so every resource clearly names its tenant. Use when adding tables, queries, cache keys, files, object keys, queue messages, search indexes, background jobs, logs or tests in a project that uses cellframework or any cell/tenant-based design.
---

# Tenant isolation with cellframework

This skill covers cellframework's own API. The language-independent rules (keys, paths, tables,
queues, logs) live in a general `tenant-isolation` skill if you have one installed.

The goal is that nothing in the system is ever ambiguous about whose data it holds. Every
table, key, file, message, index and log line says which tenant it belongs to, and every read
and write is scoped by it. A little duplicated data is a fair price. This is one layer of a
HIPAA program, not compliance on its own.

## Principles

1. **Name the tenant everywhere.** If you cannot tell from the thing itself which tenant it
   belongs to, add the tenant to it.
2. **Scope at the boundary, enforce below it.** Enter `tenant_scope(tenant_id)` once, from the
   verified token, never from client input. Lower layers read the active tenant; they do not
   take it as an argument they might forget or get wrong.
3. **Fail closed.** No tenant in scope means an error, not "all tenants". Never add a
   "skip the check" flag; write a second, explicit admin path that is audited.
4. **Ids and references travel, records do not.** Queue messages, workflow arguments,
   cache values and logs carry ids. Read the record inside the scope that owns it.
5. **Prove it with a test.** Every new tenant-owned thing gets a test where tenant A writes,
   tenant B reads, and B sees nothing.

## Databases

- Put `tenant_id` on **every** tenant-owned table, including child and join tables, even when
  a parent row already implies it. Denormalizing is intended: it lets every query be filtered
  by tenant directly, and lets a row be checked on its own without a join.
- Use the `TenantOwned` mixin on SQLAlchemy models. The session guard then filters reads,
  updates and deletes, stamps new rows and refuses a row for another tenant.
- Index `tenant_id` first in composite indexes and unique keys: `(tenant_id, email)`, not
  `(email)`. Uniqueness is per tenant.
- Foreign keys should include `tenant_id` where the database allows it, so a child cannot
  point at another tenant's parent.
- The guard covers the ORM only. For `text()` SQL, Core statements and reporting queries put
  `WHERE tenant_id = :tenant_id` in explicitly, with the value from `active_tenant_id()`.
  On PostgreSQL turn on row-level security instead: generate the policies with
  `row_level_security_statements(tenant_owned_tables(Base.registry), setting=...)`, set
  `Cell.tenant_setting`, run the app as a non-owner, non-superuser role, and test raw SQL as
  that role. See `docs/best-practices.md`.
- Reach every database through the cell: `ctx.db_session()` for the primary and
  `ctx.db_session("reporting")` for another. `ctx.client(name)` refuses a database, so never
  build an engine yourself. Run the row-level security statements on each database.
- Do not `session.execute(insert(Model), [...])` in bulk for tenant tables: the guard refuses
  it because it skips the per-row check. Use `session.add`.

## Caches (Redis, memcached)

- The tenant is part of every key: `tenant:<id>:<name>`. Use `TenantCache` over a
  `CacheBackend`, or `tenant_key(name)`. Never build keys by hand.
- Or give each tenant its own namespace, database number or key prefix, so a flush or scan
  cannot cross tenants.
- Never use a bare user id, email or slug as a key. Those repeat across tenants.
- Set a TTL on every entry. Do not cache PHI unless the cache is covered by your agreements,
  encrypted in transit, and appears in your inventory.

## Files and object storage

- Every file name and object key includes the tenant, and the tenant is a folder:
  `tenant_id=<id>/<purpose>/date=<day>/<name>`. Build it with `tenant_path(...)`.
- Never put a user-supplied name in a path unchecked; ids and segments go through
  `ensure_safe_identifier`. No `..`, no `/` in names.
- Temp files go in a per-tenant folder and are removed when the request or job ends.
- Buckets and prefixes get policies that match the folder layout, and keys are encrypted
  with KMS.

## Queues, workflows and background jobs

- A message or workflow carries the cell id and the tenant id, plus ids of the records, never
  the records. The consumer re-enters `cell_scope` and `tenant_scope` from those values and
  verifies they match the worker's cell.
- Per-cell DBOS system database; workflow names are explicit; pass `actor` when enqueueing.
- Use SQS message attributes or a queue per cell, not a shared queue with tenant ids buried
  in the body.

## Search (Elasticsearch)

- Every document has `tenant_id`, mapped as a `keyword` (`tenant_field_mapping()`). Use a
  filtered alias per tenant: `ensure_tenant_alias` at provisioning, `TenantSearch` on the
  request path (`search`, `index_document`, `update_document`, `bulk_index`, `scan`,
  `delete_by_query`), so a query without a filter still cannot see other tenants. Keep the raw
  client on admin paths, and build queries in code: a `terms` lookup or `more_like_this` from
  a client can read another index.
- Never accept a raw query or index name from a client.

## Logs, metrics, traces, errors

- Include `tenant_id` and `cell_id` in every log line and trace so an incident can be scoped.
- Never log request bodies, query strings, tokens or record contents. Log ids and route
  templates (`/patients/{id}`).
- Error messages and `repr()` carry ids, not connection strings or secrets.
- Audit events (`cells.audit`) are separate from logs: durable, append-only, insert-only
  access for the application.

## Secrets

- Reference secrets as `${secret:NAME}`; never put a password in code, config or a spec.
- One credential per resource, so a leaked credential reaches one resource. Rotate by
  restarting every process; nothing refreshes secrets in a running pool.

## Tests

- For each tenant-owned table, cache key, file path and queue message: a test with two tenants
  that proves one cannot read, overwrite or delete the other's.
- Test the failure mode: no tenant in scope, a forged tenant id, an unsafe id (`../x`, `a:b`).
- Do not mock the tenant guard. Run it against a real database in the integration suite.

## Review checklist

- [ ] New table has `tenant_id`, an index starting with it, and `TenantOwned`.
- [ ] Every query is scoped (ORM guard, or explicit `tenant_id` filter for raw SQL).
- [ ] Cache keys go through `TenantCache` or `tenant_key`.
- [ ] Files and object keys go through `tenant_path`.
- [ ] Jobs and messages carry ids, not records, and re-enter scope.
- [ ] Logs carry `tenant_id`; nothing logs PHI.
- [ ] A two-tenant test exists and a no-scope test exists.
