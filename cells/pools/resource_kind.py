import hashlib
import json
from collections.abc import Awaitable, Callable
from typing import Any, NamedTuple

from cells.model.resource_spec import ResourceSpec


def by_resource_id(spec: ResourceSpec) -> str:
    return spec.id


def by_connection_details(spec: ResourceSpec) -> str:
    """A digest of everything that decides where a client connects, safe to log or compare."""
    details = {"url": spec.url, "region": spec.region, "options": spec.options}
    return hashlib.sha256(json.dumps(details, sort_keys=True, default=str).encode()).hexdigest()


def never_verified(spec: ResourceSpec) -> bool:
    """Fail closed: a kind that does not say how to tell an encrypted connection is refused."""
    return False


class ResourceKind(NamedTuple):
    """How to build and tear down the client for one resource type.

    Adding a new backing service means registering a kind, not editing the PoolManager.
    `pool_key` says what a client is shared by. The default is one per resource id; a kind
    whose client is per endpoint rather than per resource (SQS) overrides it.
    `identity` summarizes the connection details a pool was built from. Two specs that map to
    one pool must have the same identity, or the PoolManager refuses to hand out the pool.
    `is_encrypted` says whether a spec connects over an encrypted transport. A PoolManager that
    requires encryption refuses to build a client for a spec that does not.
    """

    create: Callable[[ResourceSpec], Awaitable[Any]]
    close: Callable[[Any], Awaitable[None]]
    pool_key: Callable[[ResourceSpec], str] = by_resource_id
    identity: Callable[[ResourceSpec], str] = by_connection_details
    is_encrypted: Callable[[ResourceSpec], bool] = never_verified
