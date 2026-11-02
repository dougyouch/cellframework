"""Elasticsearch resources. Needs the `es` extra: pip install 'cells[es]'."""

from elasticsearch import AsyncElasticsearch

from cells.model.resource_spec import ResourceSpec
from cells.pools.resource_kind import ResourceKind


async def _create_client(spec: ResourceSpec) -> AsyncElasticsearch:
    return AsyncElasticsearch(
        spec.url,
        connections_per_node=spec.options["connections_per_node"],
        request_timeout=spec.options["request_timeout"],
        max_retries=spec.options["max_retries"],
    )


async def _close_client(client: AsyncElasticsearch) -> None:
    await client.close()


def _is_encrypted(spec: ResourceSpec) -> bool:
    return spec.url.lower().startswith("https://")


ES_KIND = ResourceKind(create=_create_client, close=_close_client, is_encrypted=_is_encrypted)
