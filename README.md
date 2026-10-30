# cellframework

A small core for cell-based multi-tenancy in FastAPI and SQLAlchemy.

A **cell** is the set of resources a group of tenants uses: a database, a search
cluster, a queue. Web requests are served by one shared fleet. Each request is
resolved to a cell, and the cell decides which resources it touches. Cells may
share resources, so three cells can use one database while each has its own
queue.

> **Status:** early sketch. The code compiles, but the test suite has not yet
> been run against installed dependencies.

## What it does

- **Registry:** resolves `cell_id` to a `Cell` through a `CellStore` adapter you
  implement over your control-plane database. Results are cached with a TTL and
  can be invalidated explicitly.
- **Shared pools:** one client or pool per resource id, created lazily. Cells that
  bind the same resource share it.
- **Bulkheads:** a per-cell concurrency cap in front of the shared pool, so one
  busy cell cannot drain connections other cells need. Waiting past the timeout
  raises `BulkheadTimeoutError`.
- **Nested-session guard:** opening a second `db_session()` while one is held
  raises `NestedSessionError`. This is the pattern that deadlocks a shared pool.
- **Region guard:** a `Cell` cannot be bound to a resource in a different region.
- **Cell scope:** a context variable so workers and jobs use the same
  `current_cell()` as web requests.

## Usage

```python
from fastapi import Depends, FastAPI

from cells import (
    Bulkheads, CellContext, CellRegistry, CellRuntime, DB_KIND, PoolManager,
)
from cells.web.dependencies import get_cell_context
from cells.web.error_handlers import register_cell_error_handlers

app = FastAPI()
app.state.cell_runtime = CellRuntime(
    CellRegistry(my_cell_store, ttl_seconds=60, max_cells=1000),
    PoolManager({"db": DB_KIND}),
    Bulkheads(acquire_timeout_seconds=1.0),
)
register_cell_error_handlers(app)


@app.get("/widgets")
async def widgets(ctx: CellContext = Depends(get_cell_context)):
    async with ctx.db_session() as session:
        ...
```

Your auth layer must set `request.state.cell_id` from a verified token claim.
Requests without it get a 401.

A database `ResourceSpec` needs `pool_size`, `max_overflow` and `pool_timeout` in
`options`. Other resource types (Elasticsearch, SQS) are added by registering a
`ResourceKind` with `create` and `close` functions in the `PoolManager`.

## Layout

| Path | Role |
|---|---|
| `cells/model/` | `Cell` and `ResourceSpec` |
| `cells/registry/` | `CellRegistry` and the `CellStore` protocol |
| `cells/pools/` | `PoolManager`, `ResourceKind`, `Bulkheads`, `DB_KIND` |
| `cells/context/` | `CellContext` and `cell_scope` |
| `cells/web/` | FastAPI dependencies and error handlers |
| `cells/runtime.py` | `CellRuntime`, the composition root |

## Not included

- A `CellStore` implementation for any particular control-plane database
- Secret resolution: `ResourceSpec.url` currently holds the connection string
- Idle pool eviction, or pool replacement when a resource's credentials change
- Resource kinds other than SQLAlchemy databases

## Development

The project uses [uv](https://docs.astral.sh/uv/).

```
uv sync
uv run pytest
```

## License

MIT. See [LICENSE](LICENSE).
