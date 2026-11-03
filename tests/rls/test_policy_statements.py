import pytest
from sqlalchemy import Column, MetaData, String, Table

from cells.rls.policy_statements import row_level_security_statements
from cells.rls.tenant_setting import InvalidTenantSettingError


def _table(name: str) -> Table:
    return Table(
        name, MetaData(), Column("id", String, primary_key=True), Column("tenant_id", String)
    )


def test_each_table_is_enabled_forced_and_given_a_policy_on_the_setting():
    statements = row_level_security_statements([_table("notes")], setting="app.tenant_id")

    match = "\"tenant_id\" = current_setting('app.tenant_id', true)"
    assert statements == [
        "ALTER TABLE notes ENABLE ROW LEVEL SECURITY",
        "ALTER TABLE notes FORCE ROW LEVEL SECURITY",
        "DROP POLICY IF EXISTS cells_tenant_isolation ON notes",
        f"CREATE POLICY cells_tenant_isolation ON notes USING ({match}) WITH CHECK ({match})",
    ]


def test_a_reserved_word_table_name_is_quoted():
    statements = row_level_security_statements([_table("order")], setting="app.tenant_id")

    assert statements[0] == 'ALTER TABLE "order" ENABLE ROW LEVEL SECURITY'


def test_every_table_gets_statements_in_order():
    statements = row_level_security_statements([_table("a"), _table("b")], setting="app.tenant_id")

    assert [s for s in statements if s.startswith("ALTER TABLE") and "ENABLE" in s] == [
        "ALTER TABLE a ENABLE ROW LEVEL SECURITY",
        "ALTER TABLE b ENABLE ROW LEVEL SECURITY",
    ]


def test_a_setting_that_could_inject_sql_is_refused():
    with pytest.raises(InvalidTenantSettingError):
        row_level_security_statements([_table("notes")], setting="app.x') OR true --")
