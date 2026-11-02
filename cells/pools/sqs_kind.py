"""SQS resources. Needs the `sqs` extra: pip install 'cells[sqs]'.

`ResourceSpec.url` is the queue URL. The client is shared per region and endpoint, not per
queue, so many cells' queues in one region use one HTTP connection pool.
"""

import aioboto3
from botocore.config import Config

from cells.model.resource_spec import ResourceSpec
from cells.pools.resource_kind import ResourceKind


async def _create_client(spec: ResourceSpec):
    client_context = aioboto3.Session().client(
        "sqs",
        region_name=spec.region,
        endpoint_url=spec.options["endpoint_url"],
        config=Config(max_pool_connections=spec.options["max_pool_connections"]),
    )
    return await client_context.__aenter__()


async def _close_client(client) -> None:
    await client.close()


def _by_region_and_endpoint(spec: ResourceSpec) -> str:
    return f"{spec.region}|{spec.options['endpoint_url']}"


def _connection_identity(spec: ResourceSpec) -> str:
    """The queue URL differs per tenant and is not part of how the client connects."""
    return f"{_by_region_and_endpoint(spec)}|{spec.options['max_pool_connections']}"


def _is_encrypted(spec: ResourceSpec) -> bool:
    """Real AWS endpoints (`None`) are always HTTPS; a custom endpoint must say so."""
    endpoint = spec.options["endpoint_url"]
    return endpoint is None or endpoint.lower().startswith("https://")


SQS_KIND = ResourceKind(
    create=_create_client,
    close=_close_client,
    pool_key=_by_region_and_endpoint,
    identity=_connection_identity,
    is_encrypted=_is_encrypted,
)
