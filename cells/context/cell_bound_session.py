from sqlalchemy.orm import Session

from cells.context.active_cell import ensure_cell_matches
from cells.context.tenant_guard import install_tenant_guard
from cells.context.tenant_setting_listener import install_tenant_setting


class CellBoundSession(Session):
    """A session that remembers its cell and refuses to run inside another cell's scope.

    `get_bind` is called for every statement and every flush, so a session stashed in a
    global, or handed to code running for a different cell, fails on first use.
    """

    def get_bind(self, *args, **kwargs):
        ensure_cell_matches(self.info["cell_id"])
        return super().get_bind(*args, **kwargs)


install_tenant_guard(CellBoundSession)
install_tenant_setting(CellBoundSession)
