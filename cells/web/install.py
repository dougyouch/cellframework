from fastapi import FastAPI, Request

from cells.audit.logging_auditor import LoggingAuditor
from cells.runtime import CellRuntime
from cells.web.cell_authorizer import CellAuthorizer
from cells.web.error_handlers import register_cell_error_handlers
from cells.web.install_audit import install_audit
from cells.web.key_extractor import CellKeyExtractor


def install_cells(
    app: FastAPI,
    runtime: CellRuntime,
    key_extractor: CellKeyExtractor,
    authorizer: CellAuthorizer,
) -> None:
    """Wire cells into a FastAPI app.

    `key_extractor` says how a request names its cell, the runtime's resolver turns that into
    a cell, and `authorizer` checks the authenticated caller may use it. There is no default
    authorizer: a service must state how callers are tied to cells.
    """
    app.state.cell_runtime = runtime
    app.state.cell_key_extractor = key_extractor
    app.state.cell_authorizer = authorizer
    install_audit(app, LoggingAuditor(), _unknown_actor)
    register_cell_error_handlers(app)


def _unknown_actor(request: Request) -> None:
    return None
