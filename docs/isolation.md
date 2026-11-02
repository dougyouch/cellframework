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
| Code opens another cell's session or client | `CellContext.db_session()` and `.client()` refuse inside another cell's scope | `CrossCellAccessError`, 500 |
| A session from one cell is used by code serving another | `CellBoundSession` checks its cell on every statement and flush, so a session kept in a global or passed across scopes fails on first use | `CrossCellAccessError`, 500 |
| A lookup uses the wrong pool | A pool is never handed out if the resource asking for it has different connection details (URL, region, options) than the one that built it. Two resources with one id but different databases cannot share. | `PoolIdentityConflictError`, 500 |
| A tenant is not found, or is found twice | No default cell. An unknown key is a 404; a key held by two cells is `AmbiguousCellError`; a failed probe with no match is raised, not treated as "not found". | 404 / 500 |
| Credentials appear in logs or tracebacks | `ResourceSpec.url` and `.options` are excluded from `repr()`; error messages carry resource ids, never connection details | none |

Every block is logged with the cells involved and the request path before the response
goes out. Outside any cell scope (admin tooling, the resolvers themselves) nothing is
blocked: a script that has to touch several cells does so by not entering a scope.

## What you still have to do

The library cannot cover these. Several are HIPAA technical or administrative safeguards.

- **Business associate agreements** with every vendor that stores or processes the data
  (AWS, Elastic, and any SaaS in the path).
- **Tenants that share a database.** Cells may share a database, and one cell may hold
  several tenants. Routing to the right cell does not separate rows inside a shared
  database. Scope every query by tenant, or give tenants separate schemas or databases.
- **Encryption.** In transit (TLS to every database, search cluster and queue; the library
  does not currently reject plain `http://` or unencrypted database URLs) and at rest
  (KMS, storage encryption).
- **Secrets.** `ResourceSpec.url` holds the connection string, including the password.
  Load it from a secrets manager and rotate it; the library has no secret resolution yet.
- **Audit controls.** The library logs blocked access. It does not record who read which
  record. Keep your own audit trail and protect it from tampering.
- **Identity and access management**, including what sits behind `request.state`: the
  claim `ClaimMatchesCell` reads must come from a verified token.
- **Logging hygiene.** Do not log request bodies or query parameters that can hold patient
  data.
- **Retention, backup, deletion, breach response** and the rest of the administrative
  safeguards.

Have your security and compliance team review the deployment, not just this repo.

## Background work

Durable workflow engines persist inputs and step results. If one stores them in a single
shared database, that database holds data from every cell. Pass identifiers into workflows,
not records, and read the data inside a step through the cell's own resources. A workflow
must carry its cell id, re-resolve it when it runs, and run inside `cell_scope`, so that it
cannot resume under a different cell.
