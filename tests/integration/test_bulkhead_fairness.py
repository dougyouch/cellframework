import asyncio
import time

import pytest
from sqlalchemy import text

from cells.context.cell_context import CellContext
from cells.pools.bulkheads import Bulkheads
from tests.builders import make_cell
from tests.integration.conftest import mysql_resource

pytestmark = pytest.mark.integration

POOL_SIZE = 4
SLOW_QUERY_SECONDS = 0.5
NOISY_QUERIES = 8


def _context(cell_id: str, resource, pools, db_concurrency: int) -> CellContext:
    cell = make_cell(id=cell_id, db_concurrency=db_concurrency, resources={"db": resource})
    return CellContext(cell, pools, Bulkheads(acquire_timeout_seconds=10))


async def _slow(ctx: CellContext) -> None:
    async with ctx.db_session() as session:
        await session.execute(text("SELECT SLEEP(:s)"), {"s": SLOW_QUERY_SECONDS})


async def _quiet_cell_latency(pools, noisy_limit: int) -> float:
    shared = mysql_resource("db-shared", "cells_shared", pool_size=POOL_SIZE)
    noisy = _context("noisy", shared, pools, db_concurrency=noisy_limit)
    quiet = _context("quiet", shared, pools, db_concurrency=2)
    load = [asyncio.create_task(_slow(noisy)) for _ in range(NOISY_QUERIES)]
    await asyncio.sleep(0.1)

    started = time.monotonic()
    async with quiet.db_session() as session:
        await session.execute(text("SELECT 1"))
    latency = time.monotonic() - started

    await asyncio.gather(*load)
    return latency


async def test_bulkhead_keeps_a_quiet_cell_fast_while_a_neighbour_saturates(pools):
    latency = await _quiet_cell_latency(pools, noisy_limit=2)

    assert latency < SLOW_QUERY_SECONDS / 2


async def test_without_a_bulkhead_the_neighbour_starves_the_quiet_cell(pools):
    latency = await _quiet_cell_latency(pools, noisy_limit=NOISY_QUERIES)

    assert latency > SLOW_QUERY_SECONDS / 2
