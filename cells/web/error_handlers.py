import logging

from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse

from cells.audit.audit_event import AuditAction, AuditOutcome
from cells.context.active_cell import CrossCellAccessError
from cells.context.active_tenant import CrossTenantAccessError, TenantScopeRequiredError
from cells.pools.bulkheads import BulkheadTimeoutError
from cells.pools.pool_manager import InsecureTransportError, PoolIdentityConflictError
from cells.resolvers.cell_resolver import CellNotFoundError
from cells.resolvers.probing_resolver import AmbiguousCellError
from cells.web.cell_authorizer import CellForbiddenError

logger = logging.getLogger(__name__)


async def _audit(
    request: Request,
    action: AuditAction,
    outcome: AuditOutcome,
    cell_id: str | None = None,
    tenant_id: str | None = None,
    detail: str | None = None,
) -> None:
    await request.app.state.request_auditor.record(
        request, action, outcome, cell_id=cell_id, tenant_id=tenant_id, detail=detail
    )


def register_cell_error_handlers(app: FastAPI) -> None:
    app.add_exception_handler(CellNotFoundError, _handle_cell_not_found)
    app.add_exception_handler(AmbiguousCellError, _handle_ambiguous_cell)
    app.add_exception_handler(CellForbiddenError, _handle_cell_forbidden)
    app.add_exception_handler(CrossCellAccessError, _handle_cross_cell_access)
    app.add_exception_handler(CrossTenantAccessError, _handle_cross_tenant_access)
    app.add_exception_handler(TenantScopeRequiredError, _handle_tenant_scope_required)
    app.add_exception_handler(PoolIdentityConflictError, _handle_pool_identity_conflict)
    app.add_exception_handler(InsecureTransportError, _handle_insecure_transport)
    app.add_exception_handler(BulkheadTimeoutError, _handle_bulkhead_timeout)


async def _handle_cell_not_found(request: Request, exc: CellNotFoundError) -> JSONResponse:
    logger.warning("404 no cell for %r on %s", exc.key, request.url.path)
    await _audit(request, AuditAction.CELL_NOT_FOUND, AuditOutcome.DENIED, detail=f"key={exc.key}")
    return JSONResponse(status_code=404, content={"detail": "cell not found"})


async def _handle_ambiguous_cell(request: Request, exc: AmbiguousCellError) -> JSONResponse:
    logger.error("500 %r is in several cells %s on %s", exc.key, exc.cell_ids, request.url.path)
    await _audit(request, AuditAction.CELL_AMBIGUOUS, AuditOutcome.BLOCKED, detail=f"key={exc.key}")
    return JSONResponse(status_code=500, content={"detail": "tenant is not unique"})


async def _handle_cell_forbidden(request: Request, exc: CellForbiddenError) -> JSONResponse:
    logger.warning(
        "403 caller claiming cell %r denied cell %r on %s",
        exc.claimed_cell_id,
        exc.cell_id,
        request.url.path,
    )
    await _audit(
        request,
        AuditAction.CELL_FORBIDDEN,
        AuditOutcome.DENIED,
        cell_id=exc.cell_id,
        detail=f"claimed_cell={exc.claimed_cell_id}",
    )
    return JSONResponse(status_code=403, content={"detail": "forbidden"})


async def _handle_cross_cell_access(request: Request, exc: CrossCellAccessError) -> JSONResponse:
    logger.error(
        "500 BLOCKED cross-cell access: scoped to %r, touched %r on %s",
        exc.active_cell_id,
        exc.requested_cell_id,
        request.url.path,
    )
    await _audit(
        request,
        AuditAction.CROSS_CELL_ACCESS,
        AuditOutcome.BLOCKED,
        cell_id=exc.requested_cell_id,
        detail=f"scoped_to={exc.active_cell_id}",
    )
    return JSONResponse(status_code=500, content={"detail": "internal error"})


async def _handle_cross_tenant_access(
    request: Request, exc: CrossTenantAccessError
) -> JSONResponse:
    logger.error(
        "500 BLOCKED cross-tenant access: scoped to %r, touched %r on %s",
        exc.active_tenant_id,
        exc.requested_tenant_id,
        request.url.path,
    )
    await _audit(
        request,
        AuditAction.CROSS_TENANT_ACCESS,
        AuditOutcome.BLOCKED,
        tenant_id=exc.requested_tenant_id,
        detail=f"scoped_to={exc.active_tenant_id}",
    )
    return JSONResponse(status_code=500, content={"detail": "internal error"})


async def _handle_tenant_scope_required(
    request: Request, exc: TenantScopeRequiredError
) -> JSONResponse:
    logger.error("500 BLOCKED unscoped tenant data access: %s on %s", exc.detail, request.url.path)
    await _audit(
        request, AuditAction.TENANT_SCOPE_REQUIRED, AuditOutcome.BLOCKED, detail=exc.detail
    )
    return JSONResponse(status_code=500, content={"detail": "internal error"})


async def _handle_pool_identity_conflict(
    request: Request, exc: PoolIdentityConflictError
) -> JSONResponse:
    logger.error("500 BLOCKED pool sharing: %s on %s", exc, request.url.path)
    await _audit(request, AuditAction.POOL_SHARING, AuditOutcome.BLOCKED, detail=str(exc))
    return JSONResponse(status_code=500, content={"detail": "internal error"})


async def _handle_insecure_transport(request: Request, exc: InsecureTransportError) -> JSONResponse:
    logger.error("500 BLOCKED unencrypted connection: %s on %s", exc, request.url.path)
    await _audit(request, AuditAction.INSECURE_TRANSPORT, AuditOutcome.BLOCKED, detail=str(exc))
    return JSONResponse(status_code=500, content={"detail": "internal error"})


async def _handle_bulkhead_timeout(request: Request, exc: BulkheadTimeoutError) -> JSONResponse:
    logger.warning(
        "503 cell %s database %s saturated (limit %s) for %s",
        exc.cell_id,
        exc.database,
        exc.limit,
        request.url.path,
    )
    return JSONResponse(
        status_code=503, content={"detail": "cell busy"}, headers={"Retry-After": "1"}
    )
