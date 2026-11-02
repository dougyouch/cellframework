from contextvars import ContextVar, Token

_active_cell_id: ContextVar[str | None] = ContextVar("cells_active_cell_id", default=None)


class CrossCellAccessError(Exception):
    """Code running for one cell touched, or tried to enter, another. A bug or an attack."""

    def __init__(self, active_cell_id: str, requested_cell_id: str):
        super().__init__(
            f"code scoped to cell {active_cell_id!r} touched cell {requested_cell_id!r}"
        )
        self.active_cell_id = active_cell_id
        self.requested_cell_id = requested_cell_id


def active_cell_id() -> str | None:
    return _active_cell_id.get()


def activate(cell_id: str) -> Token:
    """Mark the current task as working for `cell_id`. Refuses to switch to another cell."""
    ensure_cell_matches(cell_id)
    return _active_cell_id.set(cell_id)


def deactivate(token: Token) -> None:
    _active_cell_id.reset(token)


def ensure_cell_matches(cell_id: str) -> None:
    """Outside any scope anything goes (admin tooling, resolvers); inside one, only its cell."""
    active = active_cell_id()
    if active is not None and active != cell_id:
        raise CrossCellAccessError(active, cell_id)
