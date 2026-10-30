from collections.abc import Awaitable, Callable
from typing import Any, NamedTuple

from cells.model.resource_spec import ResourceSpec


class ResourceKind(NamedTuple):
    """How to build and tear down the client for one resource type.

    Adding ES or SQS means registering a kind, not editing the PoolManager.
    """

    create: Callable[[ResourceSpec], Any]
    close: Callable[[Any], Awaitable[None]]
