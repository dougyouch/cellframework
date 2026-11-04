"""Code running for one cell must not be able to reach another cell's resources."""

import pytest
from sqlalchemy import text

from cells.context.active_cell import CrossCellAccessError, active_cell_id
from cells.context.cell_context import CellContext
from cells.context.cell_scope import cell_scope
from cells.pools.bulkheads import Bulkheads
from cells.pools.db_kind import DB_KIND
from cells.pools.pool_manager import PoolManager
from tests.builders import make_cell, make_resource


@pytest.fixture
async def contexts(tmp_path):
    pools = PoolManager({"db": DB_KIND})
    bulkheads = Bulkheads(acquire_timeout_seconds=0.5)

    def context(cell_id: str) -> CellContext:
        resource = make_resource(id=cell_id, url=f"sqlite+aiosqlite:///{tmp_path}/{cell_id}.db")
        return CellContext(make_cell(id=cell_id, resources={"db": resource}), pools, bulkheads)

    yield context("a"), context("b")
    await pools.close()


@pytest.fixture
async def cells_with_reporting(tmp_path):
    pools = PoolManager({"db": DB_KIND})
    bulkheads = Bulkheads(acquire_timeout_seconds=0.5)

    def context(cell_id: str) -> CellContext:
        resources = {
            name: make_resource(
                id=f"{cell_id}-{name}", url=f"sqlite+aiosqlite:///{tmp_path}/{cell_id}-{name}.db"
            )
            for name in ("db", "reporting")
        }
        return CellContext(make_cell(id=cell_id, resources=resources), pools, bulkheads)

    yield context("a"), context("b")
    await pools.close()


async def test_entering_another_cells_scope_is_refused(contexts):
    a, b = contexts

    with cell_scope(a), pytest.raises(CrossCellAccessError) as raised:
        with cell_scope(b):
            pass

    assert (raised.value.active_cell_id, raised.value.requested_cell_id) == ("a", "b")


async def test_a_refused_scope_switch_leaves_the_original_scope_intact(contexts):
    a, b = contexts

    with cell_scope(a):
        with pytest.raises(CrossCellAccessError):
            with cell_scope(b):
                pass
        assert active_cell_id() == "a"
    assert active_cell_id() is None


async def test_reentering_the_same_cells_scope_is_fine(contexts):
    a, _ = contexts

    with cell_scope(a), cell_scope(a):
        assert active_cell_id() == "a"


async def test_opening_another_cells_session_inside_a_scope_is_refused(contexts):
    a, b = contexts

    with cell_scope(a), pytest.raises(CrossCellAccessError):
        async with b.db_session():
            pass


async def test_getting_another_cells_client_inside_a_scope_is_refused(contexts):
    a, b = contexts

    with cell_scope(a), pytest.raises(CrossCellAccessError):
        await b.client("db")


async def test_a_session_carried_into_another_cells_scope_is_refused_on_use(contexts):
    a, b = contexts

    async with a.db_session() as stashed:
        with cell_scope(b), pytest.raises(CrossCellAccessError):
            await stashed.execute(text("SELECT 1"))


async def test_a_session_works_inside_its_own_cells_scope(contexts):
    a, _ = contexts

    with cell_scope(a):
        async with a.db_session() as session:
            assert (await session.execute(text("SELECT 1"))).scalar_one() == 1


async def test_opening_another_cells_second_database_inside_a_scope_is_refused(
    cells_with_reporting,
):
    a, b = cells_with_reporting

    with cell_scope(a), pytest.raises(CrossCellAccessError):
        async with b.db_session("reporting"):
            pass


async def test_a_second_database_session_carried_into_another_cells_scope_is_refused_on_use(
    cells_with_reporting,
):
    a, b = cells_with_reporting

    async with a.db_session("reporting") as stashed:
        with cell_scope(b), pytest.raises(CrossCellAccessError):
            await stashed.execute(text("SELECT 1"))


async def test_a_second_database_works_inside_its_own_cells_scope(cells_with_reporting):
    a, _ = cells_with_reporting

    with cell_scope(a):
        async with a.db_session("reporting") as session:
            assert (await session.execute(text("SELECT 1"))).scalar_one() == 1
