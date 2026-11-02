from sqlalchemy import event
from sqlalchemy.orm import ORMExecuteState, Session, with_loader_criteria

from cells.context.active_tenant import (
    CrossTenantAccessError,
    TenantScopeRequiredError,
    require_tenant,
)
from cells.context.tenant_owned import TenantOwned


def install_tenant_guard(session_class: type[Session]) -> None:
    """Scope every ORM statement and flush on `session_class` to the active tenant."""
    event.listen(session_class, "do_orm_execute", _scope_statement)
    event.listen(session_class, "before_flush", _check_flush)


def _owned_entities(state: ORMExecuteState) -> list[str]:
    return [m.class_.__name__ for m in state.all_mappers if issubclass(m.class_, TenantOwned)]


def _scope_statement(state: ORMExecuteState) -> None:
    owned = _owned_entities(state)
    if not owned:
        return
    tenant_id = require_tenant(", ".join(owned))
    if state.is_insert:
        raise _bulk_insert_error(owned)
    state.statement = state.statement.options(
        with_loader_criteria(
            TenantOwned, lambda entity: entity.tenant_id == tenant_id, include_aliases=True
        )
    )


def _bulk_insert_error(owned: list[str]) -> TenantScopeRequiredError:
    return TenantScopeRequiredError(
        f"bulk insert into {', '.join(owned)} skips the tenant check; use session.add()"
    )


def _check_flush(session: Session, flush_context, instances) -> None:
    for row in (*session.new, *session.dirty, *session.deleted):
        if isinstance(row, TenantOwned):
            _check_row(row)


def _check_row(row: TenantOwned) -> None:
    tenant_id = require_tenant(type(row).__name__)
    if row.tenant_id is None:
        row.tenant_id = tenant_id
    elif row.tenant_id != tenant_id:
        raise CrossTenantAccessError(tenant_id, row.tenant_id)
