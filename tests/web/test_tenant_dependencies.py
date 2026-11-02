import logging

import httpx
import pytest
from fastapi import Depends, FastAPI, Request
from sqlalchemy import select
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column

from cells.context.cell_context import CellContext
from cells.context.tenant_owned import TenantOwned
from cells.pools.bulkheads import Bulkheads
from cells.pools.db_kind import DB_KIND
from cells.pools.pool_manager import PoolManager
from cells.resolvers.store_resolver import StoreResolver
from cells.runtime import CellRuntime
from cells.web.claim_matches_cell import ClaimMatchesCell
from cells.web.install import install_cells
from cells.web.install_tenants import install_tenants
from cells.web.state_key import StateKey
from cells.web.tenant_dependencies import get_tenant_context
from tests.builders import make_cell, make_resource
from tests.fakes import FakeCellStore


class Base(DeclarativeBase):
    pass


class Visit(TenantOwned, Base):
    __tablename__ = "visits"
    id: Mapped[int] = mapped_column(primary_key=True)
    note: Mapped[str]


@pytest.fixture
async def client(tmp_path):
    resource = make_resource(url=f"sqlite+aiosqlite:///{tmp_path}/shared.db")
    store = FakeCellStore({"cell-1": make_cell(resources={"db": resource})})
    runtime = CellRuntime(
        StoreResolver(store), PoolManager({"db": DB_KIND}), Bulkheads(acquire_timeout_seconds=1)
    )
    app = FastAPI()
    install_cells(app, runtime, StateKey("cell_id"), ClaimMatchesCell("cell_id"))
    install_tenants(app, StateKey("tenant_id"))

    @app.middleware("http")
    async def fake_auth(request: Request, call_next):
        request.state.cell_id = "cell-1"
        if tenant := request.headers.get("x-test-tenant"):
            request.state.tenant_id = tenant
        return await call_next(request)

    @app.post("/visits")
    async def add(note: str, ctx: CellContext = Depends(get_tenant_context)):
        async with ctx.db_session() as session:
            session.add(Visit(note=note))
            await session.commit()

    @app.get("/visits")
    async def list_visits(ctx: CellContext = Depends(get_tenant_context)):
        async with ctx.db_session() as session:
            return list((await session.execute(select(Visit.note))).scalars())

    context = await runtime.context_for("cell-1")
    async with context.db_session() as session:
        await session.run_sync(lambda s: Base.metadata.create_all(s.connection()))
    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url="http://t") as c:
        yield c
    await runtime.close()


async def test_each_tenant_in_the_cell_sees_only_its_own_rows(client):
    await client.post("/visits", params={"note": "acme"}, headers={"x-test-tenant": "acme"})
    await client.post("/visits", params={"note": "globex"}, headers={"x-test-tenant": "globex"})

    acme = await client.get("/visits", headers={"x-test-tenant": "acme"})
    globex = await client.get("/visits", headers={"x-test-tenant": "globex"})

    assert (acme.json(), globex.json()) == (["acme"], ["globex"])


async def test_a_request_with_no_tenant_is_401(client, caplog):
    with caplog.at_level(logging.WARNING):
        response = await client.get("/visits")

    assert response.status_code == 401
    assert "no tenant key" in caplog.text
