from datetime import UTC, datetime
from pathlib import PurePosixPath

import pytest

from cells.audit.audit_path import audit_path
from cells.tenancy.identifier import UnsafeIdentifierError
from tests.audit.builders import make_event


def test_a_tenants_events_go_under_its_own_folder_by_day_and_instance():
    path = audit_path(make_event(tenant_id="acme"), "task-7")

    assert path == PurePosixPath("tenant_id=acme/date=2026-11-02/audit-task-7.jsonl")


def test_events_without_a_tenant_are_kept_apart_from_every_tenant():
    path = audit_path(make_event(tenant_id=None), "task-7")

    assert path == PurePosixPath("unscoped/date=2026-11-02/audit-task-7.jsonl")


def test_the_day_is_the_events_own_utc_day():
    late = make_event(at=datetime(2026, 11, 2, 23, 59, 59, tzinfo=UTC))

    assert "date=2026-11-02" in str(audit_path(late, "t"))


@pytest.mark.parametrize("instance_id", ["../x", "a/b", ""])
def test_an_unsafe_instance_id_is_refused(instance_id):
    with pytest.raises(UnsafeIdentifierError):
        audit_path(make_event(), instance_id)


def test_an_unsafe_tenant_id_is_refused():
    with pytest.raises(UnsafeIdentifierError):
        audit_path(make_event(tenant_id="../globex"), "t")
