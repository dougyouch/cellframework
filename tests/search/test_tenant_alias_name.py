import pytest

from cells.search.tenant_alias_name import UnsafeAliasError, tenant_alias_name
from cells.tenancy.identifier import UnsafeIdentifierError


def test_the_alias_is_the_index_then_the_tenant():
    assert tenant_alias_name("visits", "acme-health.2") == "visits.acme-health.2"


@pytest.mark.parametrize("index", ["Visits", "vis.its", ".visits", "-visits", "vis its", ""])
def test_an_index_name_elasticsearch_would_misread_is_refused(index):
    with pytest.raises(UnsafeAliasError) as raised:
        tenant_alias_name(index, "acme")

    assert raised.value.kind == "index"


def test_a_tenant_id_with_capitals_is_refused_not_lowered():
    with pytest.raises(UnsafeAliasError) as raised:
        tenant_alias_name("visits", "Acme")

    assert raised.value.kind == "tenant"


@pytest.mark.parametrize("tenant", ["a/b", "a:b", "..", "", "a b", "*"])
def test_a_tenant_id_that_is_not_a_safe_identifier_is_refused(tenant):
    with pytest.raises(UnsafeIdentifierError):
        tenant_alias_name("visits", tenant)
