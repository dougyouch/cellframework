"""Finding the cell that holds a tenant slug by asking each cell's real database."""

import pytest
from sqlalchemy import text

from cells.context.cell_context import CellContext
from cells.pools.bulkheads import Bulkheads
from cells.resolvers.cell_resolver import CellNotFoundError
from cells.resolvers.probing_resolver import ProbingResolver
from cells.resolvers.static_cell_catalog import StaticCellCatalog
from tests.builders import make_cell
from tests.integration.conftest import mysql_resource

pytestmark = pytest.mark.integration


async def _slug_exists(ctx: CellContext, slug: str) -> bool:
    async with ctx.db_session() as session:
        result = await session.execute(text("SELECT 1 FROM t WHERE slug = :s"), {"s": slug})
        return result.first() is not None


async def _seed(ctx: CellContext, slug: str) -> None:
    async with ctx.db_session() as session:
        await session.execute(text("CREATE TABLE t (slug VARCHAR(64))"))
        await session.execute(text("INSERT INTO t VALUES (:s)"), {"s": slug})
        await session.commit()


async def test_resolves_a_slug_to_the_cell_whose_mysql_database_holds_it(pools):
    bulkheads = Bulkheads(acquire_timeout_seconds=5)
    cells = [
        make_cell(id="a", resources={"db": mysql_resource("db-a", "cells_a", 2)}),
        make_cell(id="b", resources={"db": mysql_resource("db-b", "cells_b", 2)}),
    ]
    await _seed(CellContext(cells[0], pools, bulkheads), "acme")
    await _seed(CellContext(cells[1], pools, bulkheads), "globex")
    resolver = ProbingResolver(StaticCellCatalog(cells), pools, bulkheads, _slug_exists)

    assert (await resolver.resolve("acme")).id == "a"
    assert (await resolver.resolve("globex")).id == "b"
    with pytest.raises(CellNotFoundError):
        await resolver.resolve("initech")
