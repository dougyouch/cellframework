from starlette.requests import Request

from cells.web.state_key import StateKey
from cells.web.subdomain_key import SubdomainKey


def _request(host: str) -> Request:
    scope = {
        "type": "http",
        "scheme": "http",
        "path": "/",
        "query_string": b"",
        "headers": [(b"host", host.encode())],
        "server": (host, 80),
    }
    return Request(scope)


def test_state_key_reads_the_named_attribute():
    request = _request("t")
    request.state.cell_id = "cell-1"

    assert StateKey("cell_id")(request) == "cell-1"


def test_state_key_is_none_when_unset():
    assert StateKey("cell_id")(_request("t")) is None


def test_subdomain_key_returns_the_slug():
    assert SubdomainKey("example.com")(_request("acme.example.com")) == "acme"


def test_subdomain_key_ignores_the_port_and_case():
    assert SubdomainKey("Example.com")(_request("ACME.example.com:8080")) == "acme"


def test_subdomain_key_is_none_for_the_bare_domain():
    assert SubdomainKey("example.com")(_request("example.com")) is None


def test_subdomain_key_is_none_for_another_domain():
    assert SubdomainKey("example.com")(_request("acme.other.com")) is None


def test_subdomain_key_is_none_for_nested_subdomains():
    assert SubdomainKey("example.com")(_request("a.b.example.com")) is None
