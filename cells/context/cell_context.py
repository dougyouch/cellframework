from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from contextvars import ContextVar
from typing import Any

from sqlalchemy.ext.asyncio import AsyncSession

from cells.context.active_cell import ensure_cell_matches
from cells.context.cell_bound_session import CellBoundSession
from cells.model.cell import Cell
from cells.model.resource_spec import ResourceSpec
from cells.pools.bulkheads import Bulkheads
from cells.pools.db_kind import DB_TYPE, PRIMARY_DATABASE
from cells.pools.pool_manager import PoolManager

_held_databases: ContextVar[frozenset[str]] = ContextVar(
    "cells_held_databases", default=frozenset()
)


class NestedSessionError(Exception):
    """A second db_session() was opened on a database already held: the pool-exhaustion deadlock."""

    def __init__(self, cell_id: str, database: str = PRIMARY_DATABASE):
        super().__init__(f"cell {cell_id} opened a nested db_session() on database {database}")
        self.cell_id = cell_id
        self.database = database


class WrongResourceAccessError(Exception):
    """A resource was asked for through the wrong door.

    Databases open with `db_session`; every other resource with `client`.
    """

    def __init__(self, cell_id: str, name: str, resource_type: str):
        super().__init__(
            f"cell {cell_id} resource {name!r} is a {resource_type!r}; "
            "databases are opened with db_session(), everything else with client()"
        )
        self.cell_id = cell_id
        self.name = name
        self.resource_type = resource_type


class CellContext:
    """Everything a request or job may touch for one cell. App code never sees a URL.

    A cell's primary database is the resource named "db". A cell may bind more databases under
    other names ("reporting"); each is opened with `db_session("reporting")` and gets the same
    protections as the primary: a session bound to the cell, the tenant guard, and its own
    concurrency limit. Databases are never handed out as a raw client.
    """

    def __init__(self, cell: Cell, pools: PoolManager, bulkheads: Bulkheads):
        self.cell = cell
        self._pools = pools
        self._bulkheads = bulkheads

    @asynccontextmanager
    async def db_session(self, database: str = PRIMARY_DATABASE) -> AsyncIterator[AsyncSession]:
        ensure_cell_matches(self.cell.id)
        spec = self._resource_of_type(database, DB_TYPE)
        held = _held_databases.get()
        if database in held:
            raise NestedSessionError(self.cell.id, database)
        async with self._bulkheads.slot(self.cell.id, self.cell.db_concurrency, database):
            token = _held_databases.set(held | {database})
            try:
                async with await self._open_session(spec) as session:
                    yield session
            finally:
                _held_databases.reset(token)

    async def client(self, resource_name: str) -> Any:
        ensure_cell_matches(self.cell.id)
        spec = self.cell.resource(resource_name)
        if spec.type == DB_TYPE:
            raise WrongResourceAccessError(self.cell.id, resource_name, spec.type)
        return await self._pools.client(spec)

    def _resource_of_type(self, name: str, resource_type: str) -> ResourceSpec:
        spec = self.cell.resource(name)
        if spec.type != resource_type:
            raise WrongResourceAccessError(self.cell.id, name, spec.type)
        return spec

    async def _open_session(self, spec: ResourceSpec) -> AsyncSession:
        engine = await self._pools.client(spec)
        session = AsyncSession(engine, expire_on_commit=False, sync_session_class=CellBoundSession)
        session.sync_session.info["cell_id"] = self.cell.id
        session.sync_session.info["tenant_setting"] = self.cell.tenant_setting
        return session
