from cells.context.cell_context import CellContext
from cells.pools.bulkheads import Bulkheads
from cells.pools.pool_manager import PoolManager
from cells.registry.cell_registry import CellRegistry


class CellRuntime:
    """Composition root. One per process; web requests and workers both build contexts from it."""

    def __init__(self, registry: CellRegistry, pools: PoolManager, bulkheads: Bulkheads):
        self.registry = registry
        self._pools = pools
        self._bulkheads = bulkheads

    async def context_for(self, cell_id: str) -> CellContext:
        cell = await self.registry.get(cell_id)
        return CellContext(cell, self._pools, self._bulkheads)

    async def close(self) -> None:
        await self._pools.close()
