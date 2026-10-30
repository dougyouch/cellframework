from typing import Any

from cells.model.cell import Cell
from cells.model.resource_spec import ResourceSpec


def make_resource(**overrides: Any) -> ResourceSpec:
    fields: dict[str, Any] = {
        "id": "db-1",
        "type": "db",
        "region": "us",
        "url": "sqlite+aiosqlite://",
        "options": {"pool_size": 2, "max_overflow": 0, "pool_timeout": 1},
    }
    return ResourceSpec(**{**fields, **overrides})


def make_cell(**overrides: Any) -> Cell:
    fields: dict[str, Any] = {
        "id": "cell-1",
        "region": "us",
        "db_concurrency": 2,
        "resources": {"db": make_resource()},
    }
    return Cell(**{**fields, **overrides})
