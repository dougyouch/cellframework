import asyncio
import logging
from collections.abc import Mapping
from typing import Any

from cells.model.resource_spec import ResourceSpec
from cells.pools.resource_kind import ResourceKind
from cells.secrets.secret_resolver import SecretResolver
from cells.secrets.spec_secrets import SpecSecrets
from cells.secrets.unconfigured_secrets import UnconfiguredSecrets

logger = logging.getLogger(__name__)

PoolId = tuple[str, str]


class PoolIdentityConflictError(Exception):
    """Two resources claimed one pool but disagree on where it connects. Never share it."""

    def __init__(self, resource_id: str, pool_id: PoolId):
        super().__init__(
            f"resource {resource_id!r} maps to {pool_id[0]} pool {pool_id[1]!r}, "
            "which was built from different connection details"
        )
        self.resource_id = resource_id
        self.pool_id = pool_id


class InsecureTransportError(Exception):
    """A resource would connect without encryption and the PoolManager requires it."""

    def __init__(self, resource_id: str, resource_type: str):
        super().__init__(
            f"{resource_type} resource {resource_id!r} does not use an encrypted connection"
        )
        self.resource_id = resource_id
        self.resource_type = resource_type


class PoolManager:
    """Lazy client/pool per resource, shared by every cell bound to that resource.

    `require_encryption` is on unless a caller turns it off, so plaintext connections to
    anything but a local development service are a deliberate choice.
    `secrets` fills `${secret:REFERENCE}` tokens when a client is built. Pools are compared by
    the references, so a secret's value is never hashed or kept on a spec. Without a resolver,
    a spec that holds a reference is refused.
    """

    def __init__(
        self,
        kinds: Mapping[str, ResourceKind],
        *,
        require_encryption: bool = True,
        secrets: SecretResolver | None = None,
    ):
        self._kinds = kinds
        self._require_encryption = require_encryption
        self._secrets = SpecSecrets(secrets or UnconfiguredSecrets())
        self._clients: dict[PoolId, tuple[ResourceKind, Any, str]] = {}
        self._creation_locks: dict[PoolId, asyncio.Lock] = {}

    async def client(self, spec: ResourceSpec) -> Any:
        kind = self._kinds[spec.type]
        pool_id = (spec.type, kind.pool_key(spec))
        identity = kind.identity(spec)
        if pool_id not in self._clients:
            await self._create(pool_id, kind, spec, identity)
        _, client, built_from = self._clients[pool_id]
        if built_from != identity:
            raise PoolIdentityConflictError(spec.id, pool_id)
        return client

    async def close(self) -> None:
        for pool_id, (kind, client, _) in self._clients.items():
            try:
                await kind.close(client)
            except Exception:
                logger.exception("failed closing pool %s", pool_id)
        self._clients.clear()
        self._creation_locks.clear()

    async def _create(
        self, pool_id: PoolId, kind: ResourceKind, spec: ResourceSpec, identity: str
    ) -> None:
        lock = self._creation_locks.setdefault(pool_id, asyncio.Lock())
        async with lock:
            if pool_id not in self._clients:
                resolved = await self._secrets.resolved(spec)
                self._ensure_transport(kind, resolved)
                self._clients[pool_id] = (kind, await kind.create(resolved), identity)

    def _ensure_transport(self, kind: ResourceKind, spec: ResourceSpec) -> None:
        if self._require_encryption and not kind.is_encrypted(spec):
            raise InsecureTransportError(spec.id, spec.type)
