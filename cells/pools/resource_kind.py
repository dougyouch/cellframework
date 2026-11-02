from collections.abc import Awaitable, Callable
from typing import Any, NamedTuple

from cells.model.resource_spec import ResourceSpec


def by_resource_id(spec: ResourceSpec) -> str:
    return spec.id


class ResourceKind(NamedTuple):
    """How to build and tear down the client for one resource type.

    Adding a new backing service means registering a kind, not editing the PoolManager.
    `pool_key` says what a client is shared by. The default is one per resource id; a kind
    whose client is per endpoint rather than per resource (SQS) overrides it.
    """

    create: Callable[[ResourceSpec], Awaitable[Any]]
    close: Callable[[Any], Awaitable[None]]
    pool_key: Callable[[ResourceSpec], str] = by_resource_id
