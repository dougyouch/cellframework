from cells.search.drop_tenant_alias import drop_tenant_alias
from cells.search.ensure_tenant_alias import ensure_tenant_alias
from tests.search.fake_search_client import FakeSearchClient


async def test_the_alias_filters_on_the_tenant_field_and_routes_when_asked():
    client = FakeSearchClient()

    alias = await ensure_tenant_alias(client, "visits", "acme", routing=True)

    assert alias == "visits.acme"
    assert client.calls == [
        (
            "put_alias",
            {
                "index": "visits",
                "name": "visits.acme",
                "filter": {"term": {"tenant_id": "acme"}},
                "routing": "acme",
            },
        )
    ]


async def test_routing_can_be_left_off_and_the_field_renamed():
    client = FakeSearchClient()

    await ensure_tenant_alias(client, "visits", "acme", routing=False, tenant_field="owner")

    _, call = client.calls[0]
    assert (call["filter"], call["routing"]) == ({"term": {"owner": "acme"}}, None)


async def test_dropping_removes_only_that_tenants_alias():
    client = FakeSearchClient()

    await drop_tenant_alias(client, "visits", "acme")

    assert client.calls == [("delete_alias", {"index": "visits", "name": "visits.acme"})]
