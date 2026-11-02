"""A cell's DBOS system database, for enqueueing work. Needs the `dbos` extra.

`ResourceSpec.url` is the cell's DBOS system database URL. The client only enqueues and reads
workflows; the worker process for that cell is the one that runs them.
"""

from dbos import DBOSClient

from cells.model.resource_spec import ResourceSpec
from cells.pools.database_url import is_encrypted_database_url
from cells.pools.resource_kind import ResourceKind


async def _create_client(spec: ResourceSpec) -> DBOSClient:
    return DBOSClient(
        system_database_url=spec.url,
        system_database_pool_size=spec.options["pool_size"],
    )


async def _close_client(client: DBOSClient) -> None:
    client.destroy()


DBOS_KIND = ResourceKind(
    create=_create_client, close=_close_client, is_encrypted=is_encrypted_database_url
)
