from pathlib import PurePosixPath

import pytest

from cells.context.active_tenant import TenantScopeRequiredError, tenant_scope
from cells.tenancy.identifier import UnsafeIdentifierError
from cells.tenancy.namespaced import namespaced_key, namespaced_path, tenant_key, tenant_path


def test_a_key_carries_its_tenant():
    assert namespaced_key("acme", "profile:7") == "tenant:acme:profile:7"


def test_a_path_puts_every_file_under_the_tenants_folder():
    assert namespaced_path("acme", "audit", "2026") == PurePosixPath("tenant_id=acme/audit/2026")


def test_a_path_segment_cannot_climb_out_of_the_tenants_folder():
    with pytest.raises(UnsafeIdentifierError):
        namespaced_path("acme", "..", "globex")


def test_an_unsafe_tenant_cannot_build_a_key_or_a_path():
    with pytest.raises(UnsafeIdentifierError):
        namespaced_key("a:b", "x")
    with pytest.raises(UnsafeIdentifierError):
        namespaced_path("../globex", "x")


def test_the_scoped_helpers_use_the_active_tenant():
    with tenant_scope("acme"):
        assert tenant_key("profile") == "tenant:acme:profile"
        assert tenant_path("exports") == PurePosixPath("tenant_id=acme/exports")


def test_the_scoped_helpers_refuse_to_run_without_a_tenant():
    with pytest.raises(TenantScopeRequiredError):
        tenant_key("profile")
    with pytest.raises(TenantScopeRequiredError):
        tenant_path("exports")


def test_entering_a_tenant_scope_with_an_unsafe_id_is_refused():
    with pytest.raises(UnsafeIdentifierError):
        with tenant_scope("../globex"):
            pass
