from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from contextvars import ContextVar
from typing import Any

from sqlalchemy.ext.asyncio import AsyncSession

from cells.context.active_cell import ensure_cell_matches
from cells.context.cell_bound_session import CellBoundSession
from cells.model.cell import Cell
from cells.pools.bulkheads import Bulkheads
from cells.pools.pool_manager import PoolManager

_holding_session: ContextVar[bool] = ContextVar("cells_holding_session", default=False)


class NestedSessionError(Exception):
    """A second db_session() was opened while one is held: the pool-exhaustion deadlock."""

    def __init__(self, cell_id: str):
        super().__init__(f"cell {cell_id} opened a nested db_session()")
        self.cell_id = cell_id


class CellContext:
    """Everything a request or job may touch for one cell. App code never sees a URL."""

    def __init__(self, cell: Cell, pools: PoolManager, bulkheads: Bulkheads):
        self.cell = cell
        self._pools = pools
        self._bulkheads = bulkheads

    @asynccontextmanager
    async def db_session(self) -> AsyncIterator[AsyncSession]:
        ensure_cell_matches(self.cell.id)
        if _holding_session.get():
            raise NestedSessionError(self.cell.id)
        async with self._bulkheads.slot(self.cell.id, self.cell.db_concurrency):
            token = _holding_session.set(True)
            try:
                async with await self._open_session() as session:
                    yield session
            finally:
                _holding_session.reset(token)

    async def client(self, resource_type: str) -> Any:
        ensure_cell_matches(self.cell.id)
        return await self._pools.client(self.cell.resource(resource_type))

    async def _open_session(self) -> AsyncSession:
        engine = await self._pools.client(self.cell.resource("db"))
        session = AsyncSession(engine, expire_on_commit=False, sync_session_class=CellBoundSession)
        session.sync_session.info["cell_id"] = self.cell.id
        session.sync_session.info["tenant_setting"] = self.cell.tenant_setting
        return session
