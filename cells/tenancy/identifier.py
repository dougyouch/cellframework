import re

_SAFE = re.compile(r"[A-Za-z0-9][A-Za-z0-9_.-]{0,63}")


class UnsafeIdentifierError(ValueError):
    """An id that could escape its namespace in a cache key, a file path or an object key."""

    def __init__(self, kind: str, value: str):
        super().__init__(f"{kind} id {value!r} is not a safe identifier")
        self.kind = kind


def ensure_safe_identifier(kind: str, value: str) -> str:
    """Letters, digits, `_`, `.` and `-`, starting with a letter or digit, at most 64.

    Tenant and cell ids end up in keys and paths. Rejecting `/`, `:`, `..`, spaces and the
    rest here means no later code has to escape them, and one tenant's id can never name
    another tenant's key or folder.
    """
    if not _SAFE.fullmatch(value) or ".." in value:
        raise UnsafeIdentifierError(kind, value)
    return value
