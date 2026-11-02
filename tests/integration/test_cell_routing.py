import pytest
from sqlalchemy import text

from cells.context.cell_context import CellContext
from cells.pools.bulkheads import Bulkheads
from tests.builders import make_cell
from tests.integration.conftest import mysql_resource

pytestmark = pytest.mark.integration


def _context(cell_id: str, resource, pools) -> CellContext:
    cell = make_cell(id=cell_id, resources={"db": resource})
    return CellContext(cell, pools, Bulkheads(acquire_timeout_seconds=5))


async def _insert(ctx: CellContext, value: str) -> None:
    async with ctx.db_session() as session:
        await session.execute(text("CREATE TABLE IF NOT EXISTS t (v VARCHAR(32))"))
        await session.execute(text("INSERT INTO t VALUES (:v)"), {"v": value})
        await session.commit()


async def _values(ctx: CellContext) -> list[str]:
    async with ctx.db_session() as session:
        return [row[0] for row in await session.execute(text("SELECT v FROM t"))]


async def test_cells_on_different_databases_are_isolated(pools):
    a = _context("a", mysql_resource("db-a", "cells_a", pool_size=2), pools)
    b = _context("b", mysql_resource("db-b", "cells_b", pool_size=2), pools)

    await _insert(a, "from-a")
    await _insert(b, "from-b")

    assert await _values(a) == ["from-a"]
    assert await _values(b) == ["from-b"]


async def test_cells_on_one_database_see_the_same_data(pools):
    shared = mysql_resource("db-shared", "cells_shared", pool_size=2)
    a = _context("a", shared, pools)
    b = _context("b", shared, pools)

    await _insert(a, "from-a")

    assert await _values(b) == ["from-a"]
    assert await a.client("db") is await b.client("db")
