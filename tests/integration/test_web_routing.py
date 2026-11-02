import httpx
import pytest
from fastapi import Depends, FastAPI, Request
from sqlalchemy import text

from cells.context.cell_context import CellContext
from cells.pools.bulkheads import Bulkheads
from cells.pools.db_kind import DB_KIND
from cells.pools.pool_manager import PoolManager
from cells.resolvers.cached_resolver import CachedResolver
from cells.resolvers.store_resolver import StoreResolver
from cells.runtime import CellRuntime
from cells.web.claim_matches_cell import ClaimMatchesCell
from cells.web.dependencies import get_cell_context
from cells.web.install import install_cells
from cells.web.state_key import StateKey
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
        CachedResolver(StoreResolver(store), ttl_seconds=60, max_keys=10),
        PoolManager({"db": DB_KIND}, require_encryption=False),
        Bulkheads(acquire_timeout_seconds=5),
    )
    install_cells(app, runtime, StateKey("cell_id"), ClaimMatchesCell("cell_id"))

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
