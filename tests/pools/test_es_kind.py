import pytest
from elasticsearch import AsyncElasticsearch

from cells.pools.es_kind import ES_KIND
from cells.pools.pool_manager import InsecureTransportError, PoolManager
from tests.builders import make_resource


def _es_resource(resource_id: str = "es-1"):
    return make_resource(
        id=resource_id,
        type="es",
        url="http://localhost:9200",
        options={"connections_per_node": 3, "request_timeout": 5, "max_retries": 1},
    )


async def test_builds_an_async_client_and_shares_it_per_resource():
    pools = PoolManager({"es": ES_KIND}, require_encryption=False)

    client = await pools.client(_es_resource())

    assert isinstance(client, AsyncElasticsearch)
    assert client is await pools.client(_es_resource())
    assert client is not await pools.client(_es_resource("es-2"))
    await pools.close()


async def test_an_http_cluster_is_refused_and_an_https_one_is_allowed():
    pools = PoolManager({"es": ES_KIND})

    with pytest.raises(InsecureTransportError):
        await pools.client(_es_resource())

    secure = _es_resource("es-2").model_copy(update={"url": "https://es.example:9200"})
    assert await pools.client(secure) is not None
    await pools.close()
