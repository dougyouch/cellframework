from cachetools import TTLCache

from cells.model.cell import Cell
from cells.resolvers.cell_resolver import CellResolver


class CachedResolver:
    """TTL cache in front of any resolver, so the control plane stays off the hot path."""

    def __init__(self, inner: CellResolver, ttl_seconds: float, max_keys: int):
        self._inner = inner
        self._cache: TTLCache[str, Cell] = TTLCache(maxsize=max_keys, ttl=ttl_seconds)

    async def resolve(self, key: str) -> Cell:
        cell = self._cache.get(key)
        if cell is None:
            cell = await self._inner.resolve(key)
            self._cache[key] = cell
        return cell

    def invalidate(self, key: str) -> None:
        self._cache.pop(key, None)
