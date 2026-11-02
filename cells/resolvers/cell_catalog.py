from collections.abc import Sequence
from typing import Protocol

from cells.model.cell import Cell


class CellCatalog(Protocol):
    """Every cell a ProbingResolver may search."""

    async def list_cells(self) -> Sequence[Cell]: ...
