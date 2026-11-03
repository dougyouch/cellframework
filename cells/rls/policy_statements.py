from collections.abc import Iterable

from sqlalchemy import Table
from sqlalchemy.dialects import postgresql

from cells.rls.tenant_setting import ensure_tenant_setting

POLICY_NAME = "cells_tenant_isolation"

_quote = postgresql.dialect().identifier_preparer.quote


def row_level_security_statements(tables: Iterable[Table], *, setting: str) -> list[str]:
    """PostgreSQL statements that make the database itself filter `tables` by tenant.

    Each table must have a `tenant_id` column (a `TenantOwned` model does). A row is visible
    and writable only when its `tenant_id` equals the transaction's `setting`, which
    `CellBoundSession` sets from the active `tenant_scope`. With no setting nothing matches, so
    the policy fails closed. `FORCE` makes the table's owner obey the policy too. Run these as
    the migration role, and run the application as a different, non-owner role without
    `BYPASSRLS`; superusers and such roles ignore policies.
    """
    ensure_tenant_setting(setting)
    return [statement for table in tables for statement in _table_statements(table, setting)]


def _table_statements(table: Table, setting: str) -> list[str]:
    name = _quote(table.name)
    match = f"\"tenant_id\" = current_setting('{setting}', true)"
    return [
        f"ALTER TABLE {name} ENABLE ROW LEVEL SECURITY",
        f"ALTER TABLE {name} FORCE ROW LEVEL SECURITY",
        f"DROP POLICY IF EXISTS {POLICY_NAME} ON {name}",
        f"CREATE POLICY {POLICY_NAME} ON {name} USING ({match}) WITH CHECK ({match})",
    ]
