import asyncio
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager


class BulkheadTimeoutError(Exception):
    def __init__(self, cell_id: str, limit: int, database: str = "db"):
        super().__init__(f"cell {cell_id} has no free slot on database {database} (limit {limit})")
        self.cell_id = cell_id
        self.limit = limit
        self.database = database


class Bulkheads:
    """Per-cell, per-database concurrency cap in front of a shared pool.

    One busy cell queues against its own limit instead of draining the pool that other cells
    share. A cell with several databases gets a separate cap for each, so a busy reporting
    database cannot use up the slots its primary database needs.
    """

    def __init__(self, acquire_timeout_seconds: float):
        self._acquire_timeout = acquire_timeout_seconds
        self._semaphores: dict[tuple[str, str, int], asyncio.Semaphore] = {}

    @asynccontextmanager
    async def slot(self, cell_id: str, limit: int, database: str = "db") -> AsyncIterator[None]:
        semaphore = self._semaphore_for(cell_id, database, limit)
        await self._acquire(semaphore, cell_id, database, limit)
        try:
            yield
        finally:
            semaphore.release()

    def _semaphore_for(self, cell_id: str, database: str, limit: int) -> asyncio.Semaphore:
        key = (cell_id, database, limit)
        if key not in self._semaphores:
            self._semaphores[key] = asyncio.Semaphore(limit)
        return self._semaphores[key]

    async def _acquire(
        self, semaphore: asyncio.Semaphore, cell_id: str, database: str, limit: int
    ) -> None:
        try:
            async with asyncio.timeout(self._acquire_timeout):
                await semaphore.acquire()
        except TimeoutError as exc:
            raise BulkheadTimeoutError(cell_id, limit, database) from exc
