from cells.model.cell import Cell
from cells.resolvers.cell_resolver import CellNotFoundError
from cells.resolvers.cell_store import CellStore


class StoreResolver:
    """The key is a cell id, e.g. a claim in the auth token."""

    def __init__(self, store: CellStore):
        self._store = store

    async def resolve(self, key: str) -> Cell:
        cell = await self._store.fetch_cell(key)
        if cell is None:
            raise CellNotFoundError(key)
        return cell
