import pytest

from cells.resolvers.cell_resolver import CellNotFoundError
from cells.resolvers.directory_resolver import DirectoryResolver
from cells.resolvers.store_resolver import StoreResolver
from tests.builders import make_cell
from tests.fakes import FakeCellStore


class FakeDirectory:
    def __init__(self, tenants: dict[str, str]):
        self.tenants = tenants

    async def cell_id_for(self, key: str) -> str | None:
        return self.tenants.get(key)


def _resolver(tenants: dict[str, str]) -> DirectoryResolver:
    cells = StoreResolver(FakeCellStore({"cell-1": make_cell(id="cell-1")}))
    return DirectoryResolver(FakeDirectory(tenants), cells)


async def test_resolves_a_tenant_to_its_cell():
    cell = await _resolver({"acme": "cell-1"}).resolve("acme")

    assert cell.id == "cell-1"


async def test_unknown_tenant_raises():
    with pytest.raises(CellNotFoundError) as raised:
        await _resolver({}).resolve("acme")

    assert raised.value.key == "acme"


async def test_tenant_pointing_at_a_missing_cell_raises():
    with pytest.raises(CellNotFoundError) as raised:
        await _resolver({"acme": "gone"}).resolve("acme")

    assert raised.value.key == "gone"
