from typing import Protocol

from cells.model.cell import Cell


class CellNotFoundError(Exception):
    def __init__(self, key: str):
        super().__init__(f"no cell found for {key!r}")
        self.key = key


class CellResolver(Protocol):
    """Turns a key (a cell id, a tenant slug, whatever the app selects on) into a Cell.

    Raises CellNotFoundError when the key matches no cell.
    """

    async def resolve(self, key: str) -> Cell: ...
