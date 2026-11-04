import asyncio

import pytest
from sqlalchemy import text

from cells.context.cell_context import CellContext, NestedSessionError, WrongResourceAccessError
from cells.context.cell_scope import NoCellScopeError, cell_scope, current_cell
from cells.pools.bulkheads import Bulkheads, BulkheadTimeoutError
from cells.pools.db_kind import DB_KIND
from cells.pools.pool_manager import PoolManager
from cells.pools.resource_kind import ResourceKind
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
    await pools.close()


async def test_nested_db_session_fails_loudly(tmp_path):
    pools = PoolManager({"db": DB_KIND})
    ctx = _context(make_cell(resources={"db": _sqlite_resource(tmp_path, "db-1")}), pools)

    async with ctx.db_session():
        with pytest.raises(NestedSessionError):
            async with ctx.db_session():
                pass
    await pools.close()


def _two_database_context(tmp_path, pools: PoolManager, **cell_fields) -> CellContext:
    resources = {
        "db": _sqlite_resource(tmp_path, "primary"),
        "reporting": _sqlite_resource(tmp_path, "reporting"),
    }
    return _context(make_cell(resources=resources, **cell_fields), pools)


async def test_a_second_database_is_opened_by_name_and_holds_its_own_data(tmp_path):
    pools = PoolManager({"db": DB_KIND})
    ctx = _two_database_context(tmp_path, pools)

    async with ctx.db_session() as session:
        await session.execute(text("CREATE TABLE t (v TEXT)"))
        await session.execute(text("INSERT INTO t VALUES ('primary')"))
        await session.commit()
    async with ctx.db_session("reporting") as session:
        await session.execute(text("CREATE TABLE t (v TEXT)"))
        await session.execute(text("INSERT INTO t VALUES ('reporting')"))
        await session.commit()

    assert await _read(ctx) == ["primary"]
    async with ctx.db_session("reporting") as session:
        assert [r[0] for r in await session.execute(text("SELECT v FROM t"))] == ["reporting"]
    await pools.close()


async def test_a_second_database_session_is_bound_to_the_cell(tmp_path):
    pools = PoolManager({"db": DB_KIND})
    ctx = _two_database_context(tmp_path, pools, tenant_setting="app.tenant_id")

    async with ctx.db_session("reporting") as session:
        assert session.sync_session.info["cell_id"] == ctx.cell.id
        assert session.sync_session.info["tenant_setting"] == "app.tenant_id"
    await pools.close()


async def test_two_databases_can_be_held_at_once_but_not_the_same_one_twice(tmp_path):
    pools = PoolManager({"db": DB_KIND})
    ctx = _two_database_context(tmp_path, pools)

    async with ctx.db_session(), ctx.db_session("reporting"):
        with pytest.raises(NestedSessionError) as raised:
            async with ctx.db_session("reporting"):
                pass

    assert raised.value.database == "reporting"
    async with ctx.db_session("reporting"):
        pass
    await pools.close()


async def test_each_database_has_its_own_concurrency_limit(tmp_path):
    pools = PoolManager({"db": DB_KIND})
    ctx = _two_database_context(tmp_path, pools, db_concurrency=1)
    holding, release = asyncio.Event(), asyncio.Event()

    async def hold_reporting() -> None:
        async with ctx.db_session("reporting"):
            holding.set()
            await release.wait()

    holder = asyncio.create_task(hold_reporting())
    await holding.wait()

    async with ctx.db_session():
        pass
    with pytest.raises(BulkheadTimeoutError) as raised:
        async with ctx.db_session("reporting"):
            pass

    release.set()
    await holder
    assert raised.value.database == "reporting"
    await pools.close()


async def test_a_database_is_never_handed_out_as_a_raw_client(tmp_path):
    pools = PoolManager({"db": DB_KIND})
    ctx = _two_database_context(tmp_path, pools)

    for name in ("db", "reporting"):
        with pytest.raises(WrongResourceAccessError) as raised:
            await ctx.client(name)
        assert (raised.value.cell_id, raised.value.name) == (ctx.cell.id, name)
    await pools.close()


async def test_a_resource_that_is_not_a_database_cannot_open_a_session(tmp_path):
    queue = make_resource(id="q-1", type="sqs", url="http://queue.example", options={})
    ctx = _context(
        make_cell(resources={"db": _sqlite_resource(tmp_path, "d"), "queue": queue}),
        PoolManager({}),
    )

    with pytest.raises(WrongResourceAccessError) as raised:
        async with ctx.db_session("queue"):
            pass

    assert raised.value.resource_type == "sqs"


async def test_an_unknown_database_name_fails_loudly(tmp_path):
    ctx = _context(make_cell(resources={"db": _sqlite_resource(tmp_path, "d")}), PoolManager({}))

    with pytest.raises(KeyError):
        async with ctx.db_session("reporting"):
            pass


async def test_a_non_database_client_is_still_returned(tmp_path):
    queue = make_resource(id="q-1", type="sqs", url="http://queue.example", options={})
    sentinel = object()

    async def create(spec):
        return sentinel

    async def close(client):
        return None

    pools = PoolManager(
        {"sqs": ResourceKind(create=create, close=close, is_encrypted=lambda s: True)}
    )
    ctx = _context(
        make_cell(resources={"db": _sqlite_resource(tmp_path, "d"), "queue": queue}), pools
    )

    assert await ctx.client("queue") is sentinel


async def test_current_cell_requires_scope():
    with pytest.raises(NoCellScopeError):
        current_cell()


async def test_current_cell_inside_scope(tmp_path):
    ctx = _context(make_cell(), PoolManager({"db": DB_KIND}))
    with cell_scope(ctx):
        assert current_cell() is ctx
    with pytest.raises(NoCellScopeError):
        current_cell()
