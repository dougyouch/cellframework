import logging

from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse

from cells.context.active_cell import CrossCellAccessError
from cells.pools.bulkheads import BulkheadTimeoutError
from cells.pools.pool_manager import PoolIdentityConflictError
from cells.resolvers.cell_resolver import CellNotFoundError
from cells.resolvers.probing_resolver import AmbiguousCellError
from cells.web.cell_authorizer import CellForbiddenError

logger = logging.getLogger(__name__)


def register_cell_error_handlers(app: FastAPI) -> None:
    app.add_exception_handler(CellNotFoundError, _handle_cell_not_found)
    app.add_exception_handler(AmbiguousCellError, _handle_ambiguous_cell)
    app.add_exception_handler(CellForbiddenError, _handle_cell_forbidden)
    app.add_exception_handler(CrossCellAccessError, _handle_cross_cell_access)
    app.add_exception_handler(PoolIdentityConflictError, _handle_pool_identity_conflict)
    app.add_exception_handler(BulkheadTimeoutError, _handle_bulkhead_timeout)


async def _handle_cell_not_found(request: Request, exc: CellNotFoundError) -> JSONResponse:
    logger.warning("404 no cell for %r on %s", exc.key, request.url.path)
    return JSONResponse(status_code=404, content={"detail": "cell not found"})


async def _handle_ambiguous_cell(request: Request, exc: AmbiguousCellError) -> JSONResponse:
    logger.error("500 %r is in several cells %s on %s", exc.key, exc.cell_ids, request.url.path)
    return JSONResponse(status_code=500, content={"detail": "tenant is not unique"})


async def _handle_cell_forbidden(request: Request, exc: CellForbiddenError) -> JSONResponse:
    logger.warning(
        "403 caller claiming cell %r denied cell %r on %s",
        exc.claimed_cell_id,
        exc.cell_id,
        request.url.path,
    )
    return JSONResponse(status_code=403, content={"detail": "forbidden"})


async def _handle_cross_cell_access(request: Request, exc: CrossCellAccessError) -> JSONResponse:
    logger.error(
        "500 BLOCKED cross-cell access: scoped to %r, touched %r on %s",
        exc.active_cell_id,
        exc.requested_cell_id,
        request.url.path,
    )
    return JSONResponse(status_code=500, content={"detail": "internal error"})


async def _handle_pool_identity_conflict(
    request: Request, exc: PoolIdentityConflictError
) -> JSONResponse:
    logger.error("500 BLOCKED pool sharing: %s on %s", exc, request.url.path)
    return JSONResponse(status_code=500, content={"detail": "internal error"})


async def _handle_bulkhead_timeout(request: Request, exc: BulkheadTimeoutError) -> JSONResponse:
    logger.warning(
        "503 cell %s saturated (limit %s) for %s", exc.cell_id, exc.limit, request.url.path
    )
    return JSONResponse(
        status_code=503, content={"detail": "cell busy"}, headers={"Retry-After": "1"}
    )
