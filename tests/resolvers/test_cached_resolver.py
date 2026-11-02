import pytest

from cells.resolvers.cached_resolver import CachedResolver
from cells.resolvers.cell_resolver import CellNotFoundError
from cells.resolvers.store_resolver import StoreResolver
from tests.builders import make_cell
from tests.fakes import FakeCellStore


def _cached(store: FakeCellStore) -> CachedResolver:
    return CachedResolver(StoreResolver(store), ttl_seconds=60, max_keys=10)


async def test_caches_after_first_resolve():
    store = FakeCellStore({"cell-1": make_cell()})
    resolver = _cached(store)

    await resolver.resolve("cell-1")
    await resolver.resolve("cell-1")

    assert store.fetches == 1


async def test_invalidate_forces_a_fresh_resolve():
    store = FakeCellStore({"cell-1": make_cell()})
    resolver = _cached(store)

    await resolver.resolve("cell-1")
    resolver.invalidate("cell-1")
    await resolver.resolve("cell-1")

    assert store.fetches == 2


async def test_failures_are_not_cached():
    store = FakeCellStore({})
    resolver = _cached(store)

    for _ in range(2):
        with pytest.raises(CellNotFoundError):
            await resolver.resolve("nope")

    assert store.fetches == 2
