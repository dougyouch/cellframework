import logging
from collections.abc import AsyncIterator

from fastapi import Depends, HTTPException, Request

from cells.context.active_tenant import tenant_scope
from cells.context.cell_context import CellContext
from cells.web.dependencies import get_cell_context

logger = logging.getLogger(__name__)


def get_tenant_key(request: Request) -> str:
    key = request.app.state.tenant_key_extractor(request)
    if key is None:
        logger.warning("rejecting request with no tenant key: %s", request.url.path)
        raise HTTPException(status_code=401, detail="unauthenticated")
    return key


async def get_tenant_context(
    tenant_key: str = Depends(get_tenant_key),
    context: CellContext = Depends(get_cell_context),
) -> AsyncIterator[CellContext]:
    """The cell context, with every `TenantOwned` read and write limited to one tenant."""
    with tenant_scope(tenant_key):
        yield context
