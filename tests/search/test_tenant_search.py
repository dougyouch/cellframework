import pytest

from cells.context.active_tenant import (
    CrossTenantAccessError,
    TenantScopeRequiredError,
    tenant_scope,
)
from cells.search.bulk_items_failed_error import BulkItemsFailedError
from cells.search.tenant_search import TenantSearch
from tests.search.fake_search_client import FakeSearchClient


@pytest.fixture
def client():
    return FakeSearchClient()


@pytest.fixture
def visits(client):
    return TenantSearch(client, "visits")


async def test_search_and_count_go_to_the_active_tenants_alias(client, visits):
    with tenant_scope("acme"):
        await visits.search(query={"match_all": {}}, size=5)
        await visits.count()

    assert client.calls == [
        ("search", {"index": "visits.acme", "query": {"match_all": {}}, "size": 5}),
        ("count", {"index": "visits.acme"}),
    ]


async def test_a_document_is_stamped_and_given_a_tenant_prefixed_id(client, visits):
    with tenant_scope("acme"):
        await visits.index_document({"note": "hi"}, doc_id="1", refresh=True)

    assert client.calls == [
        (
            "index",
            {
                "index": "visits.acme",
                "id": "tenant:acme:1",
                "document": {"note": "hi", "tenant_id": "acme"},
                "require_alias": True,
                "refresh": True,
            },
        )
    ]


async def test_a_document_without_an_id_lets_elasticsearch_choose_one(client, visits):
    with tenant_scope("acme"):
        await visits.index_document({"tenant_id": "acme"})

    _, call = client.calls[0]
    assert call["id"] is None


async def test_a_document_naming_another_tenant_is_refused_before_any_request(client, visits):
    with tenant_scope("acme"):
        with pytest.raises(CrossTenantAccessError):
            await visits.index_document({"tenant_id": "globex"}, doc_id="1")

    assert client.calls == []


async def test_a_document_read_by_id_is_returned_when_it_belongs_to_the_tenant(client, visits):
    client.documents["tenant:acme:1"] = {"tenant_id": "acme", "note": "hi"}

    with tenant_scope("acme"):
        found = await visits.get_document("1")

    assert found["_source"]["note"] == "hi"
    assert client.calls == [("get", {"index": "visits.acme", "id": "tenant:acme:1"})]


@pytest.mark.parametrize("stored", [{"tenant_id": "globex"}, {"note": "no owner"}])
async def test_a_document_read_by_id_that_is_not_the_tenants_is_refused(client, visits, stored):
    client.documents["tenant:acme:1"] = stored

    with tenant_scope("acme"):
        with pytest.raises(CrossTenantAccessError):
            await visits.get_document("1")


async def test_delete_targets_the_tenant_prefixed_id(client, visits):
    with tenant_scope("acme"):
        await visits.delete_document("1", refresh=True)

    assert client.calls == [
        ("delete", {"index": "visits.acme", "id": "tenant:acme:1", "refresh": True})
    ]


async def test_a_custom_tenant_field_is_stamped_and_checked(client):
    owners = TenantSearch(client, "visits", tenant_field="owner")

    with tenant_scope("acme"):
        await owners.index_document({"note": "hi"}, doc_id="1")

    _, call = client.calls[0]
    assert call["document"] == {"note": "hi", "owner": "acme"}


@pytest.mark.parametrize(
    "call",
    [
        lambda s: s.search(),
        lambda s: s.count(),
        lambda s: s.index_document({}),
        lambda s: s.get_document("1"),
        lambda s: s.delete_document("1"),
    ],
)
async def test_every_call_outside_a_tenant_scope_is_refused(client, visits, call):
    with pytest.raises(TenantScopeRequiredError):
        await call(visits)

    assert client.calls == []


async def test_an_update_sends_a_partial_document_stamped_with_the_tenant(client, visits):
    with tenant_scope("acme"):
        await visits.update_document("1", {"note": "changed"}, refresh=True, retry_on_conflict=3)

    assert client.calls == [
        (
            "update",
            {
                "index": "visits.acme",
                "id": "tenant:acme:1",
                "doc": {"note": "changed", "tenant_id": "acme"},
                "doc_as_upsert": False,
                "refresh": True,
                "retry_on_conflict": 3,
                "require_alias": True,
            },
        )
    ]


async def test_an_update_can_upsert(client, visits):
    with tenant_scope("acme"):
        await visits.update_document("1", {"note": "new"}, doc_as_upsert=True)

    _, call = client.calls[0]
    assert call["doc_as_upsert"] is True


async def test_an_update_that_moves_a_document_to_another_tenant_is_refused(client, visits):
    with tenant_scope("acme"):
        with pytest.raises(CrossTenantAccessError):
            await visits.update_document("1", {"tenant_id": "globex"})

    assert client.calls == []


async def test_a_bulk_request_stamps_and_prefixes_every_document(client, visits):
    with tenant_scope("acme"):
        await visits.bulk_index([("1", {"note": "a"}), (None, {"note": "b"})], refresh=True)

    assert client.calls == [
        (
            "bulk",
            {
                "index": "visits.acme",
                "operations": [
                    {"index": {"_id": "tenant:acme:1"}},
                    {"note": "a", "tenant_id": "acme"},
                    {"index": {}},
                    {"note": "b", "tenant_id": "acme"},
                ],
                "require_alias": True,
                "refresh": True,
            },
        )
    ]


async def test_one_foreign_document_stops_the_whole_bulk_request(client, visits):
    with tenant_scope("acme"):
        with pytest.raises(CrossTenantAccessError):
            await visits.bulk_index([("1", {"note": "ok"}), ("2", {"tenant_id": "globex"})])

    assert client.calls == []


async def test_rejected_bulk_items_are_raised_with_their_errors():
    rejected = {"index": {"_id": "tenant:acme:2", "status": 400, "error": {"type": "bad"}}}
    stored = {"index": {"_id": "tenant:acme:1", "status": 201}}
    client = FakeSearchClient(bulk_response={"errors": True, "items": [stored, rejected]})

    with tenant_scope("acme"):
        with pytest.raises(BulkItemsFailedError) as raised:
            await TenantSearch(client, "visits").bulk_index([("1", {}), ("2", {})])

    assert raised.value.failures == [rejected]


async def test_delete_by_query_goes_through_the_tenants_alias(client, visits):
    with tenant_scope("acme"):
        await visits.delete_by_query(query={"match_all": {}}, refresh=True)

    assert client.calls == [
        (
            "delete_by_query",
            {"index": "visits.acme", "query": {"match_all": {}}, "refresh": True},
        )
    ]


async def test_scan_pages_through_the_alias_and_clears_the_scroll():
    client = FakeSearchClient(pages=[[{"_id": "a"}, {"_id": "b"}], [{"_id": "c"}]])

    with tenant_scope("acme"):
        hits = [hit async for hit in TenantSearch(client, "visits").scan(size=2)]

    assert [hit["_id"] for hit in hits] == ["a", "b", "c"]
    names = [name for name, _ in client.calls]
    assert names == ["search", "scroll", "scroll", "clear_scroll"]
    assert client.calls[0][1] == {
        "index": "visits.acme",
        "query": None,
        "size": 2,
        "scroll": "1m",
    }
    assert client.calls[1][1]["scroll_id"] == "scroll-1"


async def test_scan_clears_the_scroll_when_the_caller_stops_early():
    client = FakeSearchClient(pages=[[{"_id": "a"}, {"_id": "b"}]])

    with tenant_scope("acme"):
        scan = TenantSearch(client, "visits").scan()
        async for _ in scan:
            break
        await scan.aclose()

    assert client.calls[-1][0] == "clear_scroll"


async def test_scan_of_an_empty_alias_yields_nothing_and_still_clears_the_scroll():
    client = FakeSearchClient()

    with tenant_scope("acme"):
        hits = [hit async for hit in TenantSearch(client, "visits").scan(query={"match_all": {}})]

    assert hits == []
    assert [name for name, _ in client.calls] == ["search", "clear_scroll"]


@pytest.mark.parametrize(
    "call",
    [
        lambda s: s.update_document("1", {}),
        lambda s: s.bulk_index([]),
        lambda s: s.delete_by_query(query={"match_all": {}}),
        lambda s: s.scan().__anext__(),
    ],
)
async def test_the_new_calls_are_refused_outside_a_tenant_scope(client, visits, call):
    with pytest.raises(TenantScopeRequiredError):
        await call(visits)

    assert client.calls == []
