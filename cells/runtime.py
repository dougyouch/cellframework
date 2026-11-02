from cells.context.cell_context import CellContext
from cells.pools.bulkheads import Bulkheads
from cells.pools.pool_manager import PoolManager
from cells.resolvers.cell_resolver import CellResolver


class CellRuntime:
    """Composition root. One per process; web requests and workers both build contexts from it."""

    def __init__(self, resolver: CellResolver, pools: PoolManager, bulkheads: Bulkheads):
        self.resolver = resolver
        self._pools = pools
        self._bulkheads = bulkheads

    async def context_for(self, key: str) -> CellContext:
        cell = await self.resolver.resolve(key)
        return CellContext(cell, self._pools, self._bulkheads)

    async def close(self) -> None:
        await self._pools.close()
