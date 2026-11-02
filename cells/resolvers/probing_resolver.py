import asyncio
import logging
from collections.abc import Awaitable, Callable

from cells.context.cell_context import CellContext
from cells.model.cell import Cell
from cells.pools.bulkheads import Bulkheads
from cells.pools.pool_manager import PoolManager
from cells.resolvers.cell_catalog import CellCatalog
from cells.resolvers.cell_resolver import CellNotFoundError

logger = logging.getLogger(__name__)

CellProbe = Callable[[CellContext, str], Awaitable[bool]]


class AmbiguousCellError(Exception):
    def __init__(self, key: str, cell_ids: list[str]):
        super().__init__(f"{key!r} was found in more than one cell: {cell_ids}")
        self.key = key
        self.cell_ids = cell_ids


class ProbingResolver:
    """Finds the cell that holds a key by asking each cell, e.g. "does this slug exist in your DB?".

    All cells are probed concurrently, so put a CachedResolver in front of it. A probe that
    raises is logged. If another cell matched, that match wins; if nothing matched, the error
    is raised, because an unreachable cell might be the one that holds the key.
    """

    def __init__(
        self, catalog: CellCatalog, pools: PoolManager, bulkheads: Bulkheads, probe: CellProbe
    ):
        self._catalog = catalog
        self._pools = pools
        self._bulkheads = bulkheads
        self._probe = probe

    async def resolve(self, key: str) -> Cell:
        cells = await self._catalog.list_cells()
        outcomes = await asyncio.gather(
            *(self._probe_cell(cell, key) for cell in cells), return_exceptions=True
        )
        errors = self._log_errors(cells, outcomes)
        matches = [cell for cell, outcome in zip(cells, outcomes, strict=True) if outcome is True]
        if len(matches) > 1:
            raise AmbiguousCellError(key, [cell.id for cell in matches])
        if matches:
            return matches[0]
        if errors:
            raise errors[0]
        raise CellNotFoundError(key)

    async def _probe_cell(self, cell: Cell, key: str) -> bool:
        return await self._probe(CellContext(cell, self._pools, self._bulkheads), key)

    def _log_errors(self, cells, outcomes) -> list[Exception]:
        errors = []
        for cell, outcome in zip(cells, outcomes, strict=True):
            if isinstance(outcome, Exception):
                logger.warning("probe failed for cell %s", cell.id, exc_info=outcome)
                errors.append(outcome)
        return errors
