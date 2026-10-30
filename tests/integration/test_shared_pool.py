import asyncio

import pytest
from sqlalchemy import text

from cells.context.cell_context import CellContext
from cells.pools.bulkheads import Bulkheads
from tests.builders import make_cell
from tests.integration.conftest import admin_engine, mysql_resource

pytestmark = pytest.mark.integration

POOL_SIZE = 2


def _context(cell_id: str, resource, pools, db_concurrency: int) -> CellContext:
    cell = make_cell(id=cell_id, db_concurrency=db_concurrency, resources={"db": resource})
    return CellContext(cell, pools, Bulkheads(acquire_timeout_seconds=10))


async def _sleep_query(ctx: CellContext, seconds: float) -> None:
    async with ctx.db_session() as session:
        await session.execute(text("SELECT SLEEP(:s)"), {"s": seconds})


async def _peak_connections(database: str, stop: asyncio.Event) -> int:
    engine = admin_engine("cells_a")
    peak = 0
    try:
        async with engine.connect() as conn:
            while not stop.is_set():
                result = await conn.execute(
                    text("SELECT COUNT(*) FROM information_schema.processlist WHERE db = :db"),
                    {"db": database},
                )
                peak = max(peak, result.scalar_one())
                await asyncio.sleep(0.02)
    finally:
        await engine.dispose()
    return peak


async def test_cells_sharing_a_resource_never_exceed_its_pool(pools):
    shared = mysql_resource("db-shared", "cells_shared", pool_size=POOL_SIZE)
    a = _context("a", shared, pools, db_concurrency=4)
    b = _context("b", shared, pools, db_concurrency=4)
    stop = asyncio.Event()
    monitor = asyncio.create_task(_peak_connections("cells_shared", stop))

    await asyncio.gather(*(_sleep_query(ctx, 0.2) for ctx in (a, b) for _ in range(6)))
    stop.set()
    peak = await monitor

    assert 1 <= peak <= POOL_SIZE


async def test_concurrent_first_use_creates_one_pool(counting_pools):
    pools, created = counting_pools
    shared = mysql_resource("db-shared", "cells_shared", pool_size=POOL_SIZE)
    contexts = [_context(f"cell-{i}", shared, pools, db_concurrency=2) for i in range(10)]

    try:
        await asyncio.gather(*(_sleep_query(ctx, 0.01) for ctx in contexts))
    finally:
        await pools.close()

    assert created == ["db-shared"]
