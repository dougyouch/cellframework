from fastapi import FastAPI

from cells.audit.cell_auditor import CellAuditor
from cells.web.key_extractor import CellKeyExtractor
from cells.web.request_auditor import RequestAuditor


def install_audit(app: FastAPI, auditor: CellAuditor, actor: CellKeyExtractor) -> None:
    """Send audit events to `auditor`, naming the caller with `actor`.

    `actor` reads the authenticated user from the request, for example `StateKey("user_id")`
    set from a verified token. `install_cells` already logs events through `LoggingAuditor`
    with no actor; call this to send them somewhere durable and to record who made the request.
    """
    app.state.request_auditor = RequestAuditor(auditor, actor)
