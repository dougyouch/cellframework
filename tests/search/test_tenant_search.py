import pytest

from cells.context.active_tenant import (
    CrossTenantAccessError,
    TenantScopeRequiredError,
    tenant_scope,
)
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
