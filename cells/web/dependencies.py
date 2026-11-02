import logging
from collections.abc import AsyncIterator

from fastapi import Depends, HTTPException, Request

from cells.audit.audit_event import AuditAction, AuditOutcome
from cells.context.cell_context import CellContext
from cells.context.cell_scope import cell_scope
from cells.runtime import CellRuntime

logger = logging.getLogger(__name__)


def get_runtime(request: Request) -> CellRuntime:
    return request.app.state.cell_runtime


def get_cell_key(request: Request) -> str:
    key = request.app.state.cell_key_extractor(request)
    if key is None:
        logger.warning("rejecting request with no cell key: %s", request.url.path)
        raise HTTPException(status_code=401, detail="unauthenticated")
    return key


async def get_cell_context(
    request: Request,
    key: str = Depends(get_cell_key),
    runtime: CellRuntime = Depends(get_runtime),
) -> AsyncIterator[CellContext]:
    context = await runtime.context_for(key)
    request.app.state.cell_authorizer(request, context.cell)
    await request.app.state.request_auditor.record(
        request, AuditAction.CELL_ACCESS, AuditOutcome.ALLOWED, cell_id=context.cell.id
    )
    with cell_scope(context):
        yield context
