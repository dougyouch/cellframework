from fastapi import Request

from cells.model.cell import Cell
from cells.web.cell_authorizer import CellForbiddenError


class ClaimMatchesCell:
    """The caller's verified token names a cell (`request.state.<attr>`); it must be this one."""

    def __init__(self, attr: str):
        self._attr = attr

    def __call__(self, request: Request, cell: Cell) -> None:
        claimed = getattr(request.state, self._attr, None)
        if claimed != cell.id:
            raise CellForbiddenError(cell.id, claimed)
