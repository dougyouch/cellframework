from typing import Protocol

from cells.model.cell import Cell
from cells.resolvers.cell_resolver import CellNotFoundError, CellResolver


class TenantDirectory(Protocol):
    """Adapter over a control-plane tenants table: tenant key (slug, id) -> cell id."""

    async def cell_id_for(self, key: str) -> str | None: ...


class DirectoryResolver:
    """The key is a tenant; the control plane says which cell it lives in."""

    def __init__(self, directory: TenantDirectory, cells: CellResolver):
        self._directory = directory
        self._cells = cells

    async def resolve(self, key: str) -> Cell:
        cell_id = await self._directory.cell_id_for(key)
        if cell_id is None:
            raise CellNotFoundError(key)
        return await self._cells.resolve(cell_id)
