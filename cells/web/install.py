from fastapi import FastAPI

from cells.runtime import CellRuntime
from cells.web.error_handlers import register_cell_error_handlers
from cells.web.key_extractor import CellKeyExtractor


def install_cells(app: FastAPI, runtime: CellRuntime, key_extractor: CellKeyExtractor) -> None:
    """Wire cells into a FastAPI app: how a request names its cell, and how that is resolved."""
    app.state.cell_runtime = runtime
    app.state.cell_key_extractor = key_extractor
    register_cell_error_handlers(app)
