from cells.cache.cache_backend import CacheBackend
from cells.tenancy.namespaced import tenant_key


class TenantCache:
    """A cache that cannot be used without a tenant: every key is namespaced by the active one.

    Application code passes `"profile"` and the backend sees `tenant:acme:profile`. There is
    no way to read or write a key outside the active tenant's namespace, and outside a
    `tenant_scope` every call raises, so a missing scope cannot quietly share keys.
    """

    def __init__(self, backend: CacheBackend):
        self._backend = backend

    async def get(self, name: str) -> bytes | None:
        return await self._backend.get(tenant_key(name))

    async def set(self, name: str, value: bytes, ttl_seconds: float) -> None:
        await self._backend.set(tenant_key(name), value, ttl_seconds)

    async def delete(self, name: str) -> None:
        await self._backend.delete(tenant_key(name))
