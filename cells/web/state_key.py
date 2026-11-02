from fastapi import Request


class StateKey:
    """Takes the key from `request.state`, where the auth layer put it from a verified token."""

    def __init__(self, attr: str):
        self._attr = attr

    def __call__(self, request: Request) -> str | None:
        return getattr(request.state, self._attr, None)
