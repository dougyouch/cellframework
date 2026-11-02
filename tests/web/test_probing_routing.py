"""The pattern where a tenant's slug is found by asking each cell's database."""

import httpx
import pytest
from fastapi import Depends, FastAPI
from sqlalchemy import text

from cells.context.cell_context import CellContext
from cells.pools.bulkheads import Bulkheads
from cells.pools.db_kind import DB_KIND
from cells.pools.pool_manager import PoolManager
from cells.resolvers.cached_resolver import CachedResolver
from cells.resolvers.probing_resolver import ProbingResolver
from cells.resolvers.static_cell_catalog import StaticCellCatalog
from cells.runtime import CellRuntime
from cells.web.claim_matches_cell import ClaimMatchesCell
from cells.web.dependencies import get_cell_context
from cells.web.install import install_cells
from cells.web.subdomain_key import SubdomainKey
from tests.builders import make_cell, make_resource


async def _slug_exists(ctx: CellContext, slug: str) -> bool:
    async with ctx.db_session() as session:
        result = await session.execute(text("SELECT 1 FROM tenants WHERE slug = :s"), {"s": slug})
        return result.first() is not None


async def _seed(ctx: CellContext, slugs: list[str]) -> None:
    async with ctx.db_session() as session:
        await session.execute(text("CREATE TABLE tenants (slug TEXT)"))
        for slug in slugs:
            await session.execute(text("INSERT INTO tenants VALUES (:s)"), {"s": slug})
        await session.commit()


@pytest.fixture
async def client(tmp_path):
    pools = PoolManager({"db": DB_KIND})
    bulkheads = Bulkheads(acquire_timeout_seconds=1)
    cells = [
        make_cell(
            id=cell_id,
            resources={
                "db": make_resource(id=cell_id, url=f"sqlite+aiosqlite:///{tmp_path}/{cell_id}.db")
            },
        )
        for cell_id in ("cell-a", "cell-b")
    ]
    await _seed(CellContext(cells[0], pools, bulkheads), ["acme"])
    await _seed(CellContext(cells[1], pools, bulkheads), ["globex", "twin"])
    await _seed_twin_into_first_cell(CellContext(cells[0], pools, bulkheads))

    resolver = ProbingResolver(StaticCellCatalog(cells), pools, bulkheads, _slug_exists)
    runtime = CellRuntime(CachedResolver(resolver, ttl_seconds=60, max_keys=100), pools, bulkheads)
    app = FastAPI()
    install_cells(app, runtime, SubdomainKey("example.com"), ClaimMatchesCell("token_cell"))

    @app.middleware("http")
    async def fake_auth(request, call_next):
        if token_cell := request.headers.get("x-test-token-cell"):
            request.state.token_cell = token_cell
        return await call_next(request)

    @app.get("/cell")
    async def which_cell(ctx: CellContext = Depends(get_cell_context)):
        return {"cell": ctx.cell.id}

    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url="http://t") as c:
        yield c
    await runtime.close()


async def _seed_twin_into_first_cell(ctx: CellContext) -> None:
    async with ctx.db_session() as session:
        await session.execute(text("INSERT INTO tenants VALUES ('twin')"))
        await session.commit()


async def _cell_for(
    client: httpx.AsyncClient, host: str, token_cell: str | None = None
) -> httpx.Response:
    headers = {"host": host}
    if token_cell:
        headers["x-test-token-cell"] = token_cell
    return await client.get("/cell", headers=headers)


async def test_each_slug_routes_to_the_cell_whose_db_holds_it(client):
    acme = await _cell_for(client, "acme.example.com", token_cell="cell-a")
    globex = await _cell_for(client, "globex.example.com", token_cell="cell-b")

    assert (acme.json(), globex.json()) == ({"cell": "cell-a"}, {"cell": "cell-b"})


async def test_unknown_slug_is_404(client):
    assert (await _cell_for(client, "initech.example.com")).status_code == 404


async def test_slug_in_two_cells_is_a_500(client):
    assert (await _cell_for(client, "twin.example.com")).status_code == 500


async def test_host_without_a_slug_is_401(client):
    assert (await _cell_for(client, "example.com")).status_code == 401


async def test_a_caller_from_another_tenants_cell_is_403_even_though_the_slug_resolves(client):
    # acme.example.com resolves to cell-a, but this token belongs to cell-b's tenant
    assert (await _cell_for(client, "acme.example.com", token_cell="cell-b")).status_code == 403


async def test_a_caller_with_no_token_is_403(client):
    assert (await _cell_for(client, "acme.example.com")).status_code == 403
