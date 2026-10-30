import asyncio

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
from tests.builders import make_cell, make_resource
from tests.registry.test_cell_registry import FakeCellStore


@pytest.fixture
def app(tmp_path):
    resource = make_resource(url=f"sqlite+aiosqlite:///{tmp_path}/db-1.db")
    store = FakeCellStore({"cell-1": make_cell(db_concurrency=1, resources={"db": resource})})
    app = FastAPI()
    app.state.cell_runtime = CellRuntime(
        CellRegistry(store, ttl_seconds=60, max_cells=10),
        PoolManager({"db": DB_KIND}),
        Bulkheads(acquire_timeout_seconds=0.05),
    )
    app.state.holding = asyncio.Event()
    app.state.release = asyncio.Event()
    register_cell_error_handlers(app)

    @app.middleware("http")
    async def fake_auth(request: Request, call_next):
        cell_id = request.headers.get("x-test-cell")
        if cell_id:
            request.state.cell_id = cell_id
        return await call_next(request)

    @app.get("/one")
    async def one(ctx: CellContext = Depends(get_cell_context)):
        async with ctx.db_session() as session:
            return {"one": (await session.execute(text("SELECT 1"))).scalar_one()}

    @app.get("/hold")
    async def hold(request: Request, ctx: CellContext = Depends(get_cell_context)):
        async with ctx.db_session():
            request.app.state.holding.set()
            await request.app.state.release.wait()
        return {"held": True}

    return app


@pytest.fixture
async def client(app):
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://t") as c:
        yield c
    await app.state.cell_runtime.close()


async def test_request_resolves_cell_and_reaches_its_db(client):
    response = await client.get("/one", headers={"x-test-cell": "cell-1"})
    assert response.json() == {"one": 1}


async def test_missing_cell_id_is_401(client):
    assert (await client.get("/one")).status_code == 401


async def test_saturated_cell_is_503_with_retry_after(app, client):
    headers = {"x-test-cell": "cell-1"}
    holder = asyncio.create_task(client.get("/hold", headers=headers))
    await app.state.holding.wait()

    response = await client.get("/one", headers=headers)

    app.state.release.set()
    assert (await holder).status_code == 200
    assert response.status_code == 503
    assert response.headers["retry-after"] == "1"


async def test_unknown_cell_is_404(client):
    assert (await client.get("/one", headers={"x-test-cell": "ghost"})).status_code == 404
