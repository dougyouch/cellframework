import pytest

from cells.cache.memory_cache_backend import MemoryCacheBackend
from cells.cache.tenant_cache import TenantCache
from cells.context.active_tenant import TenantScopeRequiredError, tenant_scope


async def test_each_tenant_has_its_own_namespace_in_one_backend():
    backend = MemoryCacheBackend()
    cache = TenantCache(backend)

    with tenant_scope("acme"):
        await cache.set("profile", b"acme-data", 60)
    with tenant_scope("globex"):
        assert await cache.get("profile") is None
        await cache.set("profile", b"globex-data", 60)

    assert sorted(backend.keys()) == ["tenant:acme:profile", "tenant:globex:profile"]
    with tenant_scope("acme"):
        assert await cache.get("profile") == b"acme-data"


async def test_delete_only_removes_the_active_tenants_key():
    cache = TenantCache(MemoryCacheBackend())
    for tenant in ("acme", "globex"):
        with tenant_scope(tenant):
            await cache.set("k", tenant.encode(), 60)

    with tenant_scope("acme"):
        await cache.delete("k")
        assert await cache.get("k") is None
    with tenant_scope("globex"):
        assert await cache.get("k") == b"globex"


async def test_the_cache_cannot_be_used_without_a_tenant():
    cache = TenantCache(MemoryCacheBackend())

    for call in (cache.get("k"), cache.set("k", b"v", 60), cache.delete("k")):
        with pytest.raises(TenantScopeRequiredError):
            await call


async def test_the_memory_backend_expires_entries():
    now = [100.0]
    backend = MemoryCacheBackend(clock=lambda: now[0])
    await backend.set("k", b"v", ttl_seconds=10)

    assert await backend.get("k") == b"v"
    now[0] = 111.0
    assert await backend.get("k") is None
    assert backend.keys() == []
