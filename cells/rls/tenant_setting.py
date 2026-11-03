import re

DEFAULT_TENANT_SETTING = "app.tenant_id"

# A PostgreSQL custom setting is `namespace.name`. The name is written into policy SQL, so
# only this narrow shape is accepted.
TENANT_SETTING_PATTERN = r"[a-z_][a-z0-9_]*\.[a-z_][a-z0-9_]*"


class InvalidTenantSettingError(ValueError):
    def __init__(self, name: str):
        super().__init__(f"{name!r} is not a valid PostgreSQL setting name like 'app.tenant_id'")
        self.name = name


def ensure_tenant_setting(name: str) -> str:
    if not re.fullmatch(TENANT_SETTING_PATTERN, name):
        raise InvalidTenantSettingError(name)
    return name
