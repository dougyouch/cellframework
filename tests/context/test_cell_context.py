import pytest
from sqlalchemy import text

from cells.context.cell_context import CellContext, NestedSessionError
from cells.context.cell_scope import NoCellScopeError, cell_scope, current_cell
from cells.pools.bulkheads import Bulkheads
from cells.pools.db_kind import DB_KIND
from cells.pools.pool_manager import PoolManager
from tests.builders import make_cell, make_resource


def _sqlite_resource(tmp_path, resource_id: str):
    return make_resource(id=resource_id, url=f"sqlite+aiosqlite:///{tmp_path}/{resource_id}.db")


def _context(cell, pools) -> CellContext:
    return CellContext(cell, pools, Bulkheads(acquire_timeout_seconds=0.5))


async def _write(ctx: CellContext, value: str) -> None:
    async with ctx.db_session() as session:
        await session.execute(text("CREATE TABLE IF NOT EXISTS t (v TEXT)"))
        await session.execute(text("INSERT INTO t VALUES (:v)"), {"v": value})
        await session.commit()


async def _read(ctx: CellContext) -> list[str]:
    async with ctx.db_session() as session:
        rows = await session.execute(text("SELECT v FROM t"))
        return [row[0] for row in rows]


async def test_cells_with_different_dbs_are_isolated(tmp_path):
    pools = PoolManager({"db": DB_KIND})
    a = _context(make_cell(id="a", resources={"db": _sqlite_resource(tmp_path, "db-a")}), pools)
    b = _context(make_cell(id="b", resources={"db": _sqlite_resource(tmp_path, "db-b")}), pools)

    await _write(a, "from-a")
    await _write(b, "from-b")

    assert await _read(a) == ["from-a"]
    assert await _read(b) == ["from-b"]
    await pools.close()


async def test_cells_sharing_a_db_share_one_engine(tmp_path):
    pools = PoolManager({"db": DB_KIND})
    shared = _sqlite_resource(tmp_path, "db-shared")
    a = _context(make_cell(id="a", resources={"db": shared}), pools)
    b = _context(make_cell(id="b", resources={"db": shared}), pools)

    await _write(a, "from-a")

    assert await _read(b) == ["from-a"]
    assert await a.client("db") is await b.client("db")
    await pools.close()


async def test_nested_db_session_fails_loudly(tmp_path):
    pools = PoolManager({"db": DB_KIND})
    ctx = _context(make_cell(resources={"db": _sqlite_resource(tmp_path, "db-1")}), pools)

    async with ctx.db_session():
        with pytest.raises(NestedSessionError):
            async with ctx.db_session():
                pass
    await pools.close()


async def test_current_cell_requires_scope():
    with pytest.raises(NoCellScopeError):
        current_cell()


async def test_current_cell_inside_scope(tmp_path):
    ctx = _context(make_cell(), PoolManager({"db": DB_KIND}))
    with cell_scope(ctx):
        assert current_cell() is ctx
    with pytest.raises(NoCellScopeError):
        current_cell()
