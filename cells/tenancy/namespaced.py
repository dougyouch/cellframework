from pathlib import PurePosixPath

from cells.context.active_tenant import require_tenant
from cells.tenancy.identifier import ensure_safe_identifier


def namespaced_key(tenant_id: str, name: str) -> str:
    """`tenant:<id>:<name>`. The id has no `:`, so two tenants' keys can never collide."""
    return f"tenant:{ensure_safe_identifier('tenant', tenant_id)}:{name}"


def namespaced_path(tenant_id: str, *parts: str) -> PurePosixPath:
    """`tenant_id=<id>/<parts>`: every file a tenant owns lives under its own folder."""
    for part in parts:
        ensure_safe_identifier("path segment", part)
    return PurePosixPath(f"tenant_id={ensure_safe_identifier('tenant', tenant_id)}", *parts)


def tenant_key(name: str) -> str:
    """The key for `name` under the active tenant. Outside a tenant scope it is an error."""
    return namespaced_key(require_tenant(f"cache key {name!r}"), name)


def tenant_path(*parts: str) -> PurePosixPath:
    """The path for `parts` under the active tenant. Outside a tenant scope it is an error."""
    return namespaced_path(require_tenant("file path"), *parts)
