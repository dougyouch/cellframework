from collections.abc import Sequence

from cells.model.cell import Cell


class StaticCellCatalog:
    """A fixed list of cells, e.g. loaded from configuration at startup."""

    def __init__(self, cells: Sequence[Cell]):
        self._cells = tuple(cells)

    async def list_cells(self) -> Sequence[Cell]:
        return self._cells
