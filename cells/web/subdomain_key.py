from fastapi import Request


class SubdomainKey:
    """Takes the tenant slug from `<slug>.<base_domain>`.

    The Host header is chosen by the client. This only selects the cell; authenticate and
    authorize the caller against that tenant separately.
    """

    def __init__(self, base_domain: str):
        self._suffix = "." + base_domain.lower()

    def __call__(self, request: Request) -> str | None:
        host = request.url.hostname
        if host is None or not host.endswith(self._suffix):
            return None
        subdomain = host[: -len(self._suffix)]
        return None if "." in subdomain else subdomain
