import time
from collections.abc import Callable


class MemoryCacheBackend:
    """An in-process `CacheBackend` for tests and development."""

    def __init__(self, clock: Callable[[], float] = time.monotonic):
        self._clock = clock
        self._items: dict[str, tuple[float, bytes]] = {}

    async def get(self, key: str) -> bytes | None:
        item = self._items.get(key)
        if item is None or item[0] <= self._clock():
            self._items.pop(key, None)
            return None
        return item[1]

    async def set(self, key: str, value: bytes, ttl_seconds: float) -> None:
        self._items[key] = (self._clock() + ttl_seconds, value)

    async def delete(self, key: str) -> None:
        self._items.pop(key, None)

    def keys(self) -> list[str]:
        return list(self._items)
