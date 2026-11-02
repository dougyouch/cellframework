from typing import Protocol

from fastapi import Request

from cells.model.cell import Cell


class CellForbiddenError(Exception):
    def __init__(self, cell_id: str, claimed_cell_id: str | None):
        super().__init__(f"caller claiming cell {claimed_cell_id!r} may not use cell {cell_id!r}")
        self.cell_id = cell_id
        self.claimed_cell_id = claimed_cell_id


class CellAuthorizer(Protocol):
    """Decides whether the authenticated caller may use the cell the request resolved to.

    Raises CellForbiddenError if not. Selecting a cell (from a subdomain, a slug) is not
    authorization: this is the check that stops a caller reaching another tenant's cell.
    """

    def __call__(self, request: Request, cell: Cell) -> None: ...
