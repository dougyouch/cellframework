import re

from cells.tenancy.identifier import ensure_safe_identifier

_INDEX = re.compile(r"[a-z0-9][a-z0-9_-]{0,127}")


class UnsafeAliasError(ValueError):
    """An index or tenant id that cannot form a safe, unambiguous Elasticsearch alias name."""

    def __init__(self, kind: str, value: str, reason: str):
        super().__init__(f"{kind} {value!r} cannot name an alias: {reason}")
        self.kind = kind


def tenant_alias_name(index: str, tenant_id: str) -> str:
    """`<index>.<tenant_id>`, for example `visits.acme`.

    Index names hold no `.`, so the first `.` always separates index from tenant and two
    different pairs can never produce one name. Elasticsearch names are lowercase, and lowering
    an id would merge `Acme` and `acme`, so a tenant id with capitals is refused, not changed.
    """
    if not _INDEX.fullmatch(index):
        raise UnsafeAliasError("index", index, "use lowercase letters, digits, `_` and `-`")
    ensure_safe_identifier("tenant", tenant_id)
    if tenant_id != tenant_id.lower():
        raise UnsafeAliasError("tenant", tenant_id, "Elasticsearch names must be lowercase")
    return f"{index}.{tenant_id}"
