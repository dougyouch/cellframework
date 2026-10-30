import httpx
import pytest
from fastapi import Depends, FastAPI, Request
from sqlalchemy import text

from cells.context.cell_context import CellContext
from cells.pools.bulkheads import Bulkheads
from cells.pools.db_kind import DB_KIND
from cells.pools.pool_manager import PoolManager
from cells.registry.cell_registry import CellRegistry
from cells.runtime import CellRuntime
from cells.web.dependencies import get_cell_context
from cells.web.error_handlers import register_cell_error_handlers
from tests.builders import make_cell
from tests.fakes import FakeCellStore
from tests.integration.conftest import mysql_resource

pytestmark = pytest.mark.integration


@pytest.fixture
async def client():
    store = FakeCellStore(
        {
            "cell-a": make_cell(
                id="cell-a", resources={"db": mysql_resource("db-a", "cells_a", 2)}
            ),
            "cell-b": make_cell(
                id="cell-b", resources={"db": mysql_resource("db-b", "cells_b", 2)}
            ),
        }
    )
    app = FastAPI()
    runtime = CellRuntime(
        CellRegistry(store, ttl_seconds=60, max_cells=10),
        PoolManager({"db": DB_KIND}),
        Bulkheads(acquire_timeout_seconds=5),
    )
    app.state.cell_runtime = runtime
    register_cell_error_handlers(app)

    @app.middleware("http")
    async def fake_auth(request: Request, call_next):
        request.state.cell_id = request.headers["x-test-cell"]
        return await call_next(request)

    @app.get("/database")
    async def database(ctx: CellContext = Depends(get_cell_context)):
        async with ctx.db_session() as session:
            return {"database": (await session.execute(text("SELECT DATABASE()"))).scalar_one()}

    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://t") as c:
        yield c
    await runtime.close()


async def test_each_request_reaches_its_own_cells_database(client):
    a = await client.get("/database", headers={"x-test-cell": "cell-a"})
    b = await client.get("/database", headers={"x-test-cell": "cell-b"})

    assert (a.json(), b.json()) == ({"database": "cells_a"}, {"database": "cells_b"})
