from collections.abc import Iterator
from contextlib import contextmanager
from contextvars import ContextVar

from cells.tenancy.identifier import ensure_safe_identifier

_active_tenant_id: ContextVar[str | None] = ContextVar("cells_active_tenant_id", default=None)


class CrossTenantAccessError(Exception):
    """Code running for one tenant touched another tenant's row. A bug or an attack."""

    def __init__(self, active_tenant_id: str, requested_tenant_id: str):
        super().__init__(
            f"code scoped to tenant {active_tenant_id!r} touched tenant {requested_tenant_id!r}"
        )
        self.active_tenant_id = active_tenant_id
        self.requested_tenant_id = requested_tenant_id


class TenantScopeRequiredError(Exception):
    """A tenant-owned table was used where the guard cannot tell whose rows are meant."""

    def __init__(self, detail: str):
        super().__init__(detail)
        self.detail = detail


def active_tenant_id() -> str | None:
    return _active_tenant_id.get()


@contextmanager
def tenant_scope(tenant_id: str) -> Iterator[str]:
    """Everything inside works for one tenant. Switching to a different tenant raises.

    The id must be a safe identifier, because it names cache keys, folders and object keys.
    """
    ensure_safe_identifier("tenant", tenant_id)
    active = active_tenant_id()
    if active is not None and active != tenant_id:
        raise CrossTenantAccessError(active, tenant_id)
    token = _active_tenant_id.set(tenant_id)
    try:
        yield tenant_id
    finally:
        _active_tenant_id.reset(token)


def require_tenant(what: str) -> str:
    tenant_id = active_tenant_id()
    if tenant_id is None:
        raise TenantScopeRequiredError(f"{what} used outside a tenant_scope()")
    return tenant_id
