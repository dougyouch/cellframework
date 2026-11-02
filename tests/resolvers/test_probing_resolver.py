import logging

import pytest

from cells.context.cell_context import CellContext
from cells.pools.bulkheads import Bulkheads
from cells.pools.pool_manager import PoolManager
from cells.resolvers.cell_resolver import CellNotFoundError
from cells.resolvers.probing_resolver import AmbiguousCellError, ProbingResolver
from cells.resolvers.static_cell_catalog import StaticCellCatalog
from tests.builders import make_cell


def _resolver(holders: dict[str, set[str]], broken: set[str] = frozenset()) -> ProbingResolver:
    """`holders` maps cell id to the keys that cell holds; `broken` cells fail when probed."""

    async def probe(ctx: CellContext, key: str) -> bool:
        if ctx.cell.id in broken:
            raise ConnectionError(f"{ctx.cell.id} is down")
        return key in holders[ctx.cell.id]

    cells = [make_cell(id=cell_id) for cell_id in holders]
    return ProbingResolver(
        StaticCellCatalog(cells),
        PoolManager({}),
        Bulkheads(acquire_timeout_seconds=1),
        probe,
    )


async def test_resolves_to_the_cell_that_holds_the_key():
    resolver = _resolver({"a": {"acme"}, "b": {"globex"}})

    assert (await resolver.resolve("globex")).id == "b"


async def test_key_in_no_cell_raises_not_found():
    with pytest.raises(CellNotFoundError):
        await _resolver({"a": {"acme"}, "b": set()}).resolve("initech")


async def test_key_in_several_cells_is_ambiguous():
    with pytest.raises(AmbiguousCellError) as raised:
        await _resolver({"a": {"acme"}, "b": {"acme"}}).resolve("acme")

    assert raised.value.cell_ids == ["a", "b"]


async def test_a_match_wins_even_if_another_cell_is_down(caplog):
    resolver = _resolver({"a": {"acme"}, "b": set()}, broken={"b"})

    with caplog.at_level(logging.WARNING):
        cell = await resolver.resolve("acme")

    assert cell.id == "a"
    assert "probe failed for cell b" in caplog.text


async def test_no_match_with_a_cell_down_raises_the_error_not_not_found():
    resolver = _resolver({"a": set(), "b": set()}, broken={"b"})

    with pytest.raises(ConnectionError, match="b is down"):
        await resolver.resolve("acme")
