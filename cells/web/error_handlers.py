import logging

from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse

from cells.pools.bulkheads import BulkheadTimeoutError
from cells.registry.cell_registry import CellNotFoundError

logger = logging.getLogger(__name__)


def register_cell_error_handlers(app: FastAPI) -> None:
    app.add_exception_handler(CellNotFoundError, _handle_cell_not_found)
    app.add_exception_handler(BulkheadTimeoutError, _handle_bulkhead_timeout)


async def _handle_cell_not_found(request: Request, exc: CellNotFoundError) -> JSONResponse:
    logger.warning("404 cell %s not found for %s", exc.cell_id, request.url.path)
    return JSONResponse(status_code=404, content={"detail": "cell not found"})


async def _handle_bulkhead_timeout(request: Request, exc: BulkheadTimeoutError) -> JSONResponse:
    logger.warning(
        "503 cell %s saturated (limit %s) for %s", exc.cell_id, exc.limit, request.url.path
    )
    return JSONResponse(
        status_code=503, content={"detail": "cell busy"}, headers={"Retry-After": "1"}
    )
