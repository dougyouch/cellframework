from cachetools import TTLCache

from cells.model.cell import Cell
from cells.registry.cell_store import CellStore


class CellNotFoundError(Exception):
    def __init__(self, cell_id: str):
        super().__init__(f"cell {cell_id} not found in control plane")
        self.cell_id = cell_id


class CellRegistry:
    """Resolves cell_id -> Cell, keeping the control plane off the hot path."""

    def __init__(self, store: CellStore, ttl_seconds: float, max_cells: int):
        self._store = store
        self._cache: TTLCache[str, Cell] = TTLCache(maxsize=max_cells, ttl=ttl_seconds)

    async def get(self, cell_id: str) -> Cell:
        cell = self._cache.get(cell_id)
        if cell is None:
            cell = await self._load(cell_id)
        return cell

    def invalidate(self, cell_id: str) -> None:
        self._cache.pop(cell_id, None)

    async def _load(self, cell_id: str) -> Cell:
        cell = await self._store.fetch_cell(cell_id)
        if cell is None:
            raise CellNotFoundError(cell_id)
        self._cache[cell_id] = cell
        return cell
