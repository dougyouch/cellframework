import pytest

from cells.rls.tenant_setting import (
    DEFAULT_TENANT_SETTING,
    InvalidTenantSettingError,
    ensure_tenant_setting,
)


def test_the_default_setting_is_valid():
    assert ensure_tenant_setting(DEFAULT_TENANT_SETTING) == "app.tenant_id"


@pytest.mark.parametrize(
    "name", ["tenant_id", "app.", ".id", "app.tenant-id", "App.id", "app.id'; DROP TABLE t; --"]
)
def test_a_name_that_is_not_namespace_dot_name_is_refused(name):
    with pytest.raises(InvalidTenantSettingError) as raised:
        ensure_tenant_setting(name)

    assert raised.value.name == name
