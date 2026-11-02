import pytest
from elasticsearch import AsyncElasticsearch

from cells.context.cell_context import CellContext
from cells.pools.bulkheads import Bulkheads
from tests.builders import make_cell
from tests.integration.conftest import ES_URL, REGION, es_resource

pytestmark = pytest.mark.integration

INDEX = "cells-test"


@pytest.fixture(autouse=True)
async def clean_index():
    admin = AsyncElasticsearch(ES_URL)
    await admin.indices.delete(index=INDEX, ignore_unavailable=True)
    yield
    await admin.indices.delete(index=INDEX, ignore_unavailable=True)
    await admin.close()


def _context(cell_id: str, resource, pools) -> CellContext:
    cell = make_cell(id=cell_id, region=REGION, resources={"es": resource})
    return CellContext(cell, pools, Bulkheads(acquire_timeout_seconds=5))


async def test_cells_sharing_a_cluster_share_one_client_and_see_the_same_documents(pools):
    shared = es_resource("es-shared")
    a = _context("a", shared, pools)
    b = _context("b", shared, pools)

    es_a = await a.client("es")
    await es_a.index(index=INDEX, id="1", document={"owner": "a"}, refresh=True)
    found = await (await b.client("es")).get(index=INDEX, id="1")

    assert found["_source"] == {"owner": "a"}
    assert es_a is await b.client("es")


async def test_separate_resources_get_separate_clients(pools):
    a = _context("a", es_resource("es-a"), pools)
    b = _context("b", es_resource("es-b"), pools)

    assert await a.client("es") is not await b.client("es")
