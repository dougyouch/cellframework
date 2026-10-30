import asyncio

import pytest

from cells.pools.bulkheads import BulkheadTimeoutError, Bulkheads


async def test_times_out_when_cell_is_at_its_limit():
    bulkheads = Bulkheads(acquire_timeout_seconds=0.05)

    async with bulkheads.slot("cell-1", 1):
        with pytest.raises(BulkheadTimeoutError):
            async with bulkheads.slot("cell-1", 1):
                pass


async def test_one_cell_saturating_does_not_block_another():
    bulkheads = Bulkheads(acquire_timeout_seconds=0.05)

    async with bulkheads.slot("cell-1", 1):
        async with bulkheads.slot("cell-2", 1):
            await asyncio.sleep(0)


async def test_slot_is_released_after_exit():
    bulkheads = Bulkheads(acquire_timeout_seconds=0.05)

    async with bulkheads.slot("cell-1", 1):
        pass
    async with bulkheads.slot("cell-1", 1):
        pass
