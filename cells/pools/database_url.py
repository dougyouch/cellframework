from sqlalchemy.engine import make_url

from cells.model.resource_spec import ResourceSpec

_UNENCRYPTED_VALUES = {"false", "0", "disable", "disabled", "allow", "prefer"}
_TLS_PARAMETERS = ("ssl", "sslmode", "ssl_ca", "ssl_cert", "ssl_key")


def is_encrypted_database_url(spec: ResourceSpec) -> bool:
    """A file database never crosses a network; otherwise the URL must ask for TLS."""
    url = make_url(spec.url)
    if url.host is None:
        return True
    return any(
        str(url.query[name]).lower() not in _UNENCRYPTED_VALUES
        for name in _TLS_PARAMETERS
        if name in url.query
    )
