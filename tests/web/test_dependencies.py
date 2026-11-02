import asyncio
import logging

import httpx
import pytest
from fastapi import Depends, FastAPI, Request
from sqlalchemy import text

from cells.context.active_tenant import CrossTenantAccessError, TenantScopeRequiredError
from cells.context.cell_context import CellContext
from cells.pools.bulkheads import Bulkheads
from cells.pools.db_kind import DB_KIND
from cells.pools.pool_manager import InsecureTransportError, PoolIdentityConflictError, PoolManager
from cells.resolvers.store_resolver import StoreResolver
from cells.runtime import CellRuntime
from cells.web.claim_matches_cell import ClaimMatchesCell
from cells.web.dependencies import get_cell_context
from cells.web.install import install_cells
from cells.web.state_key import StateKey
from tests.builders import make_cell, make_resource
from tests.fakes import FakeCellStore


@pytest.fixture
def app(tmp_path):
    resource = make_resource(url=f"sqlite+aiosqlite:///{tmp_path}/db-1.db")
    other = make_resource(id="db-2", url=f"sqlite+aiosqlite:///{tmp_path}/db-2.db")
    store = FakeCellStore(
        {
            "cell-1": make_cell(db_concurrency=1, resources={"db": resource}),
            "cell-2": make_cell(id="cell-2", resources={"db": other}),
        }
    )
    app = FastAPI()
    runtime = CellRuntime(
        StoreResolver(store),
        PoolManager({"db": DB_KIND}),
        Bulkheads(acquire_timeout_seconds=0.05),
    )
    install_cells(app, runtime, StateKey("cell_id"), ClaimMatchesCell("token_cell"))
    app.state.holding = asyncio.Event()
    app.state.release = asyncio.Event()

    @app.middleware("http")
    async def fake_auth(request: Request, call_next):
        if cell_id := request.headers.get("x-test-cell"):
            request.state.cell_id = cell_id
            request.state.token_cell = request.headers.get("x-test-token-cell", cell_id)
        return await call_next(request)

    @app.get("/cross")
    async def cross(request: Request, ctx: CellContext = Depends(get_cell_context)):
        other_cell = await request.app.state.cell_runtime.context_for("cell-2")
        async with other_cell.db_session():
            return {"leaked": True}

    @app.get("/conflict")
    async def conflict(ctx: CellContext = Depends(get_cell_context)):
        raise PoolIdentityConflictError("db-1", ("db", "db-1"))

    @app.get("/plaintext")
    async def plaintext(ctx: CellContext = Depends(get_cell_context)):
        raise InsecureTransportError("db-1", "db")

    @app.get("/cross-tenant")
    async def cross_tenant(ctx: CellContext = Depends(get_cell_context)):
        raise CrossTenantAccessError("acme", "globex")

    @app.get("/unscoped")
    async def unscoped(ctx: CellContext = Depends(get_cell_context)):
        raise TenantScopeRequiredError("Note used outside a tenant_scope()")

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


async def test_missing_cell_key_is_401(client):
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


async def test_a_token_for_another_cell_is_403(client):
    headers = {"x-test-cell": "cell-1", "x-test-token-cell": "cell-2"}

    assert (await client.get("/one", headers=headers)).status_code == 403


async def test_a_request_that_reaches_for_another_cell_is_blocked_with_a_500(client, caplog):
    with caplog.at_level(logging.ERROR):
        response = await client.get("/cross", headers={"x-test-cell": "cell-1"})

    assert response.status_code == 500
    assert "leaked" not in response.text
    assert "BLOCKED cross-cell access" in caplog.text


async def test_a_pool_identity_conflict_is_a_logged_500(client, caplog):
    with caplog.at_level(logging.ERROR):
        response = await client.get("/conflict", headers={"x-test-cell": "cell-1"})

    assert response.status_code == 500
    assert "BLOCKED pool sharing" in caplog.text


async def test_an_unencrypted_connection_is_a_logged_500(client, caplog):
    with caplog.at_level(logging.ERROR):
        response = await client.get("/plaintext", headers={"x-test-cell": "cell-1"})

    assert response.status_code == 500
    assert "BLOCKED unencrypted connection" in caplog.text


async def test_cross_tenant_and_unscoped_tenant_access_are_logged_500s(client, caplog):
    headers = {"x-test-cell": "cell-1"}
    with caplog.at_level(logging.ERROR):
        crossed = await client.get("/cross-tenant", headers=headers)
        unscoped = await client.get("/unscoped", headers=headers)

    assert (crossed.status_code, unscoped.status_code) == (500, 500)
    assert "BLOCKED cross-tenant access" in caplog.text
    assert "BLOCKED unscoped tenant data access" in caplog.text


async def test_unknown_cell_is_404(client):
    assert (await client.get("/one", headers={"x-test-cell": "ghost"})).status_code == 404
