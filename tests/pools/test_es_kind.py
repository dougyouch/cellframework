from elasticsearch import AsyncElasticsearch

from cells.pools.es_kind import ES_KIND
from cells.pools.pool_manager import PoolManager
from tests.builders import make_resource


def _es_resource(resource_id: str = "es-1"):
    return make_resource(
        id=resource_id,
        type="es",
        url="http://localhost:9200",
        options={"connections_per_node": 3, "request_timeout": 5, "max_retries": 1},
    )


async def test_builds_an_async_client_and_shares_it_per_resource():
    pools = PoolManager({"es": ES_KIND})

    client = await pools.client(_es_resource())

    assert isinstance(client, AsyncElasticsearch)
    assert client is await pools.client(_es_resource())
    assert client is not await pools.client(_es_resource("es-2"))
    await pools.close()
