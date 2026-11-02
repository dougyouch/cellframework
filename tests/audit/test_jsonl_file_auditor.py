import json

from cells.audit.jsonl_file_auditor import JsonlFileAuditor
from tests.audit.builders import make_event


async def test_each_event_is_one_json_line_in_its_tenants_folder(tmp_path):
    auditor = JsonlFileAuditor(tmp_path, "task-7")

    await auditor.record(make_event(tenant_id="acme", route="/a"))
    await auditor.record(make_event(tenant_id="acme", route="/b"))
    await auditor.record(make_event(tenant_id="globex", route="/c"))

    acme = tmp_path / "tenant_id=acme/date=2026-11-02/audit-task-7.jsonl"
    globex = tmp_path / "tenant_id=globex/date=2026-11-02/audit-task-7.jsonl"
    assert [json.loads(line)["route"] for line in acme.read_text().splitlines()] == ["/a", "/b"]
    assert [json.loads(line)["route"] for line in globex.read_text().splitlines()] == ["/c"]


async def test_events_with_no_tenant_are_written_apart(tmp_path):
    await JsonlFileAuditor(tmp_path, "t").record(make_event(tenant_id=None))

    assert (tmp_path / "unscoped/date=2026-11-02/audit-t.jsonl").exists()
    assert not list(tmp_path.glob("tenant_id=*"))
