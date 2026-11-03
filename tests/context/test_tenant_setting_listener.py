from types import SimpleNamespace

import pytest

from cells.context.active_tenant import tenant_scope
from cells.context.cell_context import CellContext
from cells.context.tenant_setting_listener import _set_tenant_setting
from cells.pools.bulkheads import Bulkheads
from cells.pools.db_kind import DB_KIND
from cells.pools.pool_manager import PoolManager
from tests.builders import make_cell, make_resource


class RecordingConnection:
    def __init__(self):
        self.executed: list[tuple[str, dict]] = []

    def execute(self, statement, parameters):
        self.executed.append((str(statement), parameters))


def _session(setting: str | None):
    return SimpleNamespace(info={"tenant_setting": setting})


def test_a_transaction_in_a_tenant_scope_sets_the_setting_locally():
    connection = RecordingConnection()

    with tenant_scope("acme"):
        _set_tenant_setting(_session("app.tenant_id"), None, connection)

    assert connection.executed == [
        (
            "SELECT set_config(:setting, :tenant_id, true)",
            {"setting": "app.tenant_id", "tenant_id": "acme"},
        )
    ]


def test_a_cell_without_a_setting_sends_nothing():
    connection = RecordingConnection()

    with tenant_scope("acme"):
        _set_tenant_setting(_session(None), None, connection)

    assert connection.executed == []


def test_no_tenant_in_scope_sends_nothing_so_the_database_matches_no_rows():
    connection = RecordingConnection()

    _set_tenant_setting(_session("app.tenant_id"), None, connection)

    assert connection.executed == []


@pytest.mark.parametrize("setting", [None, "app.tenant_id"])
async def test_the_session_carries_the_cells_setting(setting, tmp_path):
    resource = make_resource(url=f"sqlite+aiosqlite:///{tmp_path}/t.db")
    cell = make_cell(resources={"db": resource}, tenant_setting=setting)
    ctx = CellContext(cell, PoolManager({"db": DB_KIND}), Bulkheads(acquire_timeout_seconds=1))

    async with ctx.db_session() as session:
        assert session.sync_session.info["tenant_setting"] == setting
