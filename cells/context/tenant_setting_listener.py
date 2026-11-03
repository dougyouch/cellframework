from sqlalchemy import event, text
from sqlalchemy.engine import Connection
from sqlalchemy.orm import Session, SessionTransaction

from cells.context.active_tenant import active_tenant_id


def install_tenant_setting(session_class: type[Session]) -> None:
    """Tell the database which tenant each transaction works for, so row-level security applies.

    A session whose `info["tenant_setting"]` names a setting gets it set when a transaction
    begins, from the active `tenant_scope`. It is transaction-local, so a pooled connection
    never carries one tenant's id into the next request.
    """
    event.listen(session_class, "after_begin", _set_tenant_setting)


def _set_tenant_setting(
    session: Session, transaction: SessionTransaction, connection: Connection
) -> None:
    setting = session.info.get("tenant_setting")
    tenant_id = active_tenant_id()
    if setting is None or tenant_id is None:
        return
    connection.execute(
        text("SELECT set_config(:setting, :tenant_id, true)"),
        {"setting": setting, "tenant_id": tenant_id},
    )
