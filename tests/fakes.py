from cells.model.cell import Cell


class FakeCellStore:
    def __init__(self, cells: dict[str, Cell]):
        self.cells = cells
        self.fetches = 0

    async def fetch_cell(self, cell_id: str) -> Cell | None:
        self.fetches += 1
        return self.cells.get(cell_id)
