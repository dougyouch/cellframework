import pytest

from cells.resolvers.cell_resolver import CellNotFoundError
from cells.resolvers.store_resolver import StoreResolver
from tests.builders import make_cell
from tests.fakes import FakeCellStore


async def test_resolves_a_known_cell_id():
    cell = make_cell(id="cell-1")
    resolver = StoreResolver(FakeCellStore({"cell-1": cell}))

    assert await resolver.resolve("cell-1") is cell


async def test_unknown_cell_id_raises():
    with pytest.raises(CellNotFoundError) as raised:
        await StoreResolver(FakeCellStore({})).resolve("nope")

    assert raised.value.key == "nope"
