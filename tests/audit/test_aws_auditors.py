from contextlib import asynccontextmanager
from typing import Any

from cells.audit.dynamodb_auditor import DynamoDbAuditor
from cells.audit.s3_object_store import S3ObjectStore
from tests.audit.builders import make_event


class FakeClient:
    def __init__(self):
        self.calls: list[tuple[str, dict[str, Any]]] = []

    async def put_item(self, **kwargs: Any) -> None:
        self.calls.append(("put_item", kwargs))

    async def put_object(self, **kwargs: Any) -> None:
        self.calls.append(("put_object", kwargs))


def _factory(client: FakeClient):
    @asynccontextmanager
    async def factory():
        yield client

    return factory


async def test_dynamodb_writes_one_conditional_item_keyed_by_tenant():
    client = FakeClient()

    await DynamoDbAuditor(_factory(client), "audit").record(make_event(detail="why"))

    [(call, args)] = client.calls
    item = args["Item"]
    assert call == "put_item"
    assert args["TableName"] == "audit"
    assert args["ConditionExpression"] == "attribute_not_exists(pk)"
    assert item["pk"] == {"S": "tenant:acme:audit"}
    assert item["sk"]["S"].startswith("2026-11-02T12:30:00+00:00#")
    assert {k: v["S"] for k, v in item.items() if k not in ("pk", "sk")} == {
        "action": "cell_access",
        "outcome": "allowed",
        "method": "GET",
        "route": "/patients/{patient_id}",
        "actor": "user-7",
        "cell_id": "cell-1",
        "tenant_id": "acme",
        "detail": "why",
    }


async def test_dynamodb_omits_absent_fields_and_uses_an_unscoped_partition():
    client = FakeClient()

    await DynamoDbAuditor(_factory(client), "audit").record(
        make_event(tenant_id=None, actor=None, cell_id=None, detail=None)
    )

    item = client.calls[0][1]["Item"]
    assert item["pk"] == {"S": "unscoped"}
    assert not {"actor", "cell_id", "tenant_id", "detail"} & item.keys()


async def test_two_events_get_different_sort_keys_so_neither_overwrites_the_other():
    client = FakeClient()
    auditor = DynamoDbAuditor(_factory(client), "audit")

    await auditor.record(make_event())
    await auditor.record(make_event())

    first, second = (call[1]["Item"]["sk"]["S"] for call in client.calls)
    assert first != second


async def test_s3_uploads_the_file_encrypted_with_the_given_key(tmp_path):
    file = tmp_path / "audit.jsonl"
    file.write_bytes(b'{"x": 1}\n')
    client = FakeClient()

    await S3ObjectStore(_factory(client), "audit-bucket", "kms-key-1").put("tenant_id=acme/a", file)

    assert client.calls == [
        (
            "put_object",
            {
                "Bucket": "audit-bucket",
                "Key": "tenant_id=acme/a",
                "Body": b'{"x": 1}\n',
                "ServerSideEncryption": "aws:kms",
                "SSEKMSKeyId": "kms-key-1",
            },
        )
    ]


async def test_the_shared_factory_builds_a_client_for_the_service_and_region():
    from cells.aws.client_factory import aws_client_factory

    async with aws_client_factory("dynamodb", "ca-central-1", None)() as client:
        assert client.meta.service_model.service_name == "dynamodb"
        assert client.meta.region_name == "ca-central-1"
