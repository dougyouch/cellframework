from typing import Protocol


class CacheBackend(Protocol):
    """A key-value store such as Redis or memcached. It knows nothing about tenants."""

    async def get(self, key: str) -> bytes | None: ...

    async def set(self, key: str, value: bytes, ttl_seconds: float) -> None: ...

    async def delete(self, key: str) -> None: ...
