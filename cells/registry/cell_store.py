from typing import Protocol

from cells.model.cell import Cell


class CellStore(Protocol):
    """Adapter over the control-plane database. Returns None for an unknown cell."""

    async def fetch_cell(self, cell_id: str) -> Cell | None: ...
