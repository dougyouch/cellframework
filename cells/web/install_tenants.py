from fastapi import FastAPI

from cells.web.key_extractor import CellKeyExtractor


def install_tenants(app: FastAPI, tenant_key_extractor: CellKeyExtractor) -> None:
    """Say how a request names its tenant, for cells whose databases hold several.

    The key must come from the verified token (for example `StateKey("tenant_id")`), never from
    anything the client chooses, because it decides whose rows the request may read and write.
    """
    app.state.tenant_key_extractor = tenant_key_extractor
