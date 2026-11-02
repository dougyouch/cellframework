from typing import Protocol

from cells.model.cell import Cell


class CellStore(Protocol):
    """Adapter over wherever cells are defined (a control-plane DB, a file). None if unknown."""

    async def fetch_cell(self, cell_id: str) -> Cell | None: ...
