import logging
from datetime import UTC, date, datetime
from pathlib import Path

from cells.audit.audit_archiver import AuditArchiver
from cells.audit.jsonl_file_auditor import JsonlFileAuditor
from tests.audit.builders import make_event


class FakeStore:
    def __init__(self, fail_on: str | None = None):
        self.fail_on = fail_on
        self.uploaded: dict[str, str] = {}

    async def put(self, key: str, path: Path) -> None:
        if key == self.fail_on:
            raise ConnectionError("bucket unreachable")
        self.uploaded[key] = path.read_text()


async def _write(tmp_path, *days: int) -> None:
    auditor = JsonlFileAuditor(tmp_path, "t1")
    for day in days:
        await auditor.record(make_event(at=datetime(2026, 11, day, 9, tzinfo=UTC)))


async def test_finished_days_are_uploaded_under_their_relative_key_and_removed(tmp_path):
    await _write(tmp_path, 1, 2)
    store = FakeStore()

    archived = await AuditArchiver(
        tmp_path, store, today=lambda: date(2026, 11, 2)
    ).archive_finished_days()

    assert archived == 1
    assert list(store.uploaded) == ["tenant_id=acme/date=2026-11-01/audit-t1.jsonl"]
    assert not (tmp_path / "tenant_id=acme/date=2026-11-01/audit-t1.jsonl").exists()


async def test_todays_file_is_left_alone_because_it_is_still_being_written(tmp_path):
    await _write(tmp_path, 2)
    store = FakeStore()

    await AuditArchiver(tmp_path, store, today=lambda: date(2026, 11, 2)).archive_finished_days()

    assert store.uploaded == {}
    assert (tmp_path / "tenant_id=acme/date=2026-11-02/audit-t1.jsonl").exists()


async def test_a_failed_upload_keeps_the_file_logs_and_retries_next_time(tmp_path, caplog):
    await _write(tmp_path, 1)
    key = "tenant_id=acme/date=2026-11-01/audit-t1.jsonl"
    archiver = AuditArchiver(tmp_path, FakeStore(fail_on=key), today=lambda: date(2026, 11, 2))

    with caplog.at_level(logging.ERROR):
        assert await archiver.archive_finished_days() == 0

    assert (tmp_path / key).exists()
    assert "failed archiving audit file" in caplog.text
    retry = FakeStore()
    assert (
        await AuditArchiver(
            tmp_path, retry, today=lambda: date(2026, 11, 2)
        ).archive_finished_days()
        == 1
    )


async def test_the_default_clock_is_todays_utc_date(tmp_path):
    await _write(tmp_path, 1)  # 2026-11-01 is before today in any later year

    assert await AuditArchiver(tmp_path, FakeStore()).archive_finished_days() == 1
