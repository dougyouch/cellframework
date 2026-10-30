import pytest

from cells.registry.cell_registry import CellNotFoundError, CellRegistry
from tests.builders import make_cell
from tests.fakes import FakeCellStore


async def test_caches_after_first_fetch():
    store = FakeCellStore({"cell-1": make_cell()})
    registry = CellRegistry(store, ttl_seconds=60, max_cells=10)

    await registry.get("cell-1")
    await registry.get("cell-1")

    assert store.fetches == 1


async def test_invalidate_forces_refetch():
    store = FakeCellStore({"cell-1": make_cell()})
    registry = CellRegistry(store, ttl_seconds=60, max_cells=10)

    await registry.get("cell-1")
    registry.invalidate("cell-1")
    await registry.get("cell-1")

    assert store.fetches == 2


async def test_unknown_cell_raises():
    registry = CellRegistry(FakeCellStore({}), ttl_seconds=60, max_cells=10)
    with pytest.raises(CellNotFoundError):
        await registry.get("nope")
