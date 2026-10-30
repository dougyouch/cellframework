import logging
from collections.abc import Mapping
from typing import Any

from cells.model.resource_spec import ResourceSpec
from cells.pools.resource_kind import ResourceKind

logger = logging.getLogger(__name__)


class PoolManager:
    """Lazy client/pool per resource id, shared by every cell bound to that resource."""

    def __init__(self, kinds: Mapping[str, ResourceKind]):
        self._kinds = kinds
        self._clients: dict[str, tuple[ResourceKind, Any]] = {}

    def client(self, spec: ResourceSpec) -> Any:
        if spec.id not in self._clients:
            kind = self._kinds[spec.type]
            self._clients[spec.id] = (kind, kind.create(spec))
        return self._clients[spec.id][1]

    async def close(self) -> None:
        for resource_id, (kind, client) in self._clients.items():
            try:
                await kind.close(client)
            except Exception:
                logger.exception("failed closing resource %s", resource_id)
        self._clients.clear()
