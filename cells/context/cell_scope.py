from collections.abc import Iterator
from contextlib import contextmanager
from contextvars import ContextVar

from cells.context.active_cell import activate, deactivate
from cells.context.cell_context import CellContext

_current: ContextVar[CellContext | None] = ContextVar("cells_current", default=None)


class NoCellScopeError(Exception):
    def __init__(self):
        super().__init__("current_cell() called outside a cell_scope()")


@contextmanager
def cell_scope(context: CellContext) -> Iterator[CellContext]:
    """Everything inside works for one cell. Entering a different cell's scope raises."""
    active_token = activate(context.cell.id)
    token = _current.set(context)
    try:
        yield context
    finally:
        _current.reset(token)
        deactivate(active_token)


def current_cell() -> CellContext:
    context = _current.get()
    if context is None:
        raise NoCellScopeError()
    return context
