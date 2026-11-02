from datetime import datetime
from enum import StrEnum

from pydantic import BaseModel, ConfigDict


class AuditOutcome(StrEnum):
    ALLOWED = "allowed"
    DENIED = "denied"
    BLOCKED = "blocked"


class AuditAction(StrEnum):
    CELL_ACCESS = "cell_access"
    WORKFLOW_RUN = "workflow_run"
    TENANT_ACCESS = "tenant_access"
    CELL_NOT_FOUND = "cell_not_found"
    CELL_FORBIDDEN = "cell_forbidden"
    CELL_AMBIGUOUS = "cell_ambiguous"
    CROSS_CELL_ACCESS = "cross_cell_access"
    CROSS_TENANT_ACCESS = "cross_tenant_access"
    TENANT_SCOPE_REQUIRED = "tenant_scope_required"
    POOL_SHARING = "pool_sharing"
    INSECURE_TRANSPORT = "insecure_transport"


class AuditEvent(BaseModel):
    """One access decision: who tried to reach which cell and tenant, and what was decided.

    It holds ids and the route template (`/patients/{id}`), never a request body, query
    string or the concrete path, so the trail does not itself become a store of patient data.
    """

    model_config = ConfigDict(frozen=True)

    at: datetime
    action: AuditAction
    outcome: AuditOutcome
    actor: str | None
    cell_id: str | None
    tenant_id: str | None
    method: str
    route: str
    detail: str | None
