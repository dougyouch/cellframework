"""Tenant aliases on a real Elasticsearch: the cluster filters, the wrapper covers the rest."""

import pytest
from elasticsearch import ApiError, AsyncElasticsearch

from cells.context.active_tenant import (
    CrossTenantAccessError,
    TenantScopeRequiredError,
    tenant_scope,
)
from cells.search.bulk_items_failed_error import BulkItemsFailedError
from cells.search.ensure_tenant_alias import ensure_tenant_alias
from cells.search.tenant_field_mapping import tenant_field_mapping
from cells.search.tenant_search import TenantSearch
from tests.integration.conftest import ES_URL

pytestmark = pytest.mark.integration

INDEX = "cells-tenants"
TENANTS = ("acme", "globex-co")  # the hyphen is what a default text mapping would break on


@pytest.fixture
async def admin():
    client = AsyncElasticsearch(ES_URL)
    await client.indices.delete(index=INDEX, ignore_unavailable=True)
    await client.indices.create(
        index=INDEX,
        settings={"number_of_shards": 1},
        mappings={"properties": {**tenant_field_mapping(), "note": {"type": "text"}}},
    )
    for tenant in TENANTS:
        await ensure_tenant_alias(client, INDEX, tenant, routing=True)
    yield client
    await client.indices.delete(index=INDEX, ignore_unavailable=True)
    await client.close()


@pytest.fixture
async def visits(admin):
    search = TenantSearch(admin, INDEX)
    for tenant in TENANTS:
        with tenant_scope(tenant):
            await search.index_document({"note": f"{tenant} visit"}, doc_id="1", refresh=True)
    return search


async def _notes(visits: TenantSearch) -> list[str]:
    response = await visits.search(query={"match_all": {}})
    return sorted(hit["_source"]["note"] for hit in response["hits"]["hits"])


async def test_each_tenant_searches_only_its_own_documents(visits):
    for tenant in TENANTS:
        with tenant_scope(tenant):
            assert await _notes(visits) == [f"{tenant} visit"]


async def test_the_index_itself_holds_both_so_the_alias_is_what_filters(admin, visits):
    response = await admin.search(index=INDEX, query={"match_all": {}})

    assert response["hits"]["total"]["value"] == 2


async def test_two_tenants_can_use_the_same_document_id_without_colliding(visits):
    for tenant in TENANTS:
        with tenant_scope(tenant):
            found = await visits.get_document("1")
            assert found["_source"]["note"] == f"{tenant} visit"


async def test_a_tenant_cannot_count_or_delete_another_tenants_documents(visits):
    with tenant_scope("acme"):
        await visits.delete_document("1", refresh=True)

    with tenant_scope("globex-co"):
        assert await _notes(visits) == ["globex-co visit"]
        assert (await visits.count())["count"] == 1


async def test_a_write_for_a_tenant_without_an_alias_fails_and_creates_no_index(admin):
    visits = TenantSearch(admin, INDEX)

    with tenant_scope("initech"):
        with pytest.raises(ApiError):
            await visits.index_document({"note": "stray"}, doc_id="1")

    assert not await admin.indices.exists(index=f"{INDEX}.initech")


async def test_a_document_that_names_another_tenant_is_refused(visits):
    with tenant_scope("acme"):
        with pytest.raises(CrossTenantAccessError):
            await visits.index_document({"tenant_id": "globex-co", "note": "forged"}, doc_id="2")


async def test_a_foreign_document_planted_under_the_tenants_id_is_refused_on_read(admin, visits):
    await admin.index(
        index=INDEX,
        id="tenant:acme:9",
        document={"tenant_id": "globex-co", "note": "planted"},
        refresh=True,
    )

    with tenant_scope("acme"):
        with pytest.raises(CrossTenantAccessError):
            await visits.get_document("9")
        assert await _notes(visits) == ["acme visit"]


async def test_no_tenant_scope_means_no_request(visits):
    with pytest.raises(TenantScopeRequiredError):
        await visits.search(query={"match_all": {}})


async def test_an_update_changes_only_the_tenants_own_document(visits):
    with tenant_scope("acme"):
        await visits.update_document("1", {"note": "acme revisit"}, refresh=True)
        assert (await visits.get_document("1"))["_source"]["note"] == "acme revisit"

    with tenant_scope("globex-co"):
        assert (await visits.get_document("1"))["_source"]["note"] == "globex-co visit"


async def test_an_update_of_a_missing_document_fails_and_an_upsert_creates_a_stamped_one(visits):
    with tenant_scope("acme"):
        with pytest.raises(ApiError):
            await visits.update_document("7", {"note": "ghost"})
        await visits.update_document("7", {"note": "created"}, doc_as_upsert=True, refresh=True)
        found = await visits.get_document("7")

    assert found["_source"] == {"note": "created", "tenant_id": "acme"}


async def test_a_bulk_load_lands_only_in_the_tenants_alias(visits):
    with tenant_scope("acme"):
        await visits.bulk_index(
            [(f"b{n}", {"note": f"bulk {n}"}) for n in range(3)] + [(None, {"note": "auto"})],
            refresh=True,
        )
        assert (await visits.count())["count"] == 5

    with tenant_scope("globex-co"):
        assert (await visits.count())["count"] == 1


async def test_a_bulk_request_with_one_foreign_document_indexes_nothing(visits):
    with tenant_scope("acme"):
        with pytest.raises(CrossTenantAccessError):
            await visits.bulk_index(
                [("b1", {"note": "ok"}), ("b2", {"tenant_id": "globex-co", "note": "forged"})]
            )
        await visits._client.indices.refresh(index=INDEX)
        assert (await visits.count())["count"] == 1


async def test_a_bulk_item_elasticsearch_rejects_is_raised(visits):
    with tenant_scope("acme"):
        with pytest.raises(BulkItemsFailedError) as raised:
            await visits.bulk_index([("ok", {"note": "fine"}), ("bad", {"note": {"a": "b"}})])

    assert len(raised.value.failures) == 1
    assert raised.value.failures[0]["index"]["_id"] == "tenant:acme:bad"


async def test_bulk_for_a_tenant_without_an_alias_fails_and_creates_no_index(admin):
    visits = TenantSearch(admin, INDEX)

    with tenant_scope("initech"):
        with pytest.raises(BulkItemsFailedError):  # a bulk call answers 200 with item errors
            await visits.bulk_index([("1", {"note": "stray"})])

    assert not await admin.indices.exists(index=f"{INDEX}.initech")


async def test_scan_returns_every_one_of_the_tenants_documents_and_none_of_another(visits):
    with tenant_scope("acme"):
        await visits.bulk_index([(f"n{n}", {"note": f"note {n}"}) for n in range(25)], refresh=True)
        scanned = [hit async for hit in visits.scan(size=10)]

    assert len(scanned) == 26  # the 25 plus the one from the fixture
    assert {hit["_source"]["tenant_id"] for hit in scanned} == {"acme"}


async def test_scan_leaves_no_scroll_open(admin, visits):
    with tenant_scope("acme"):
        [hit async for hit in visits.scan(size=1)]

    stats = await admin.nodes.stats(metric="indices", index_metric="search")
    open_scrolls = sum(
        node["indices"]["search"]["scroll_current"] for node in stats["nodes"].values()
    )
    assert open_scrolls == 0


async def test_delete_by_query_removes_only_the_tenants_documents(visits):
    with tenant_scope("acme"):
        await visits.delete_by_query(query={"match_all": {}}, refresh=True)
        assert (await visits.count())["count"] == 0

    with tenant_scope("globex-co"):
        assert await _notes(visits) == ["globex-co visit"]
