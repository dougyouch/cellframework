import logging
from collections.abc import AsyncIterator

from fastapi import Depends, HTTPException, Request

from cells.context.cell_context import CellContext
from cells.context.cell_scope import cell_scope
from cells.runtime import CellRuntime

logger = logging.getLogger(__name__)


def get_runtime(request: Request) -> CellRuntime:
    return request.app.state.cell_runtime


def get_cell_id(request: Request) -> str:
    """The auth layer must set request.state.cell_id from a verified token claim."""
    cell_id = getattr(request.state, "cell_id", None)
    if cell_id is None:
        logger.warning("rejecting request with no cell_id on request.state: %s", request.url.path)
        raise HTTPException(status_code=401, detail="unauthenticated")
    return cell_id


async def get_cell_context(
    cell_id: str = Depends(get_cell_id),
    runtime: CellRuntime = Depends(get_runtime),
) -> AsyncIterator[CellContext]:
    context = await runtime.context_for(cell_id)
    with cell_scope(context):
        yield context
