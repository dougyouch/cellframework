import uuid

from cells.audit.audit_event import AuditEvent
from cells.aws.client_factory import ClientFactory
from cells.tenancy.namespaced import namespaced_key

UNSCOPED_PARTITION = "unscoped"


class DynamoDbAuditor:
    """One item per event. Partition key `tenant:<id>:audit` (so one tenant's trail is one query),
    sort key `<time>#<unique id>`.

    The write is conditional on the key being new, so an event cannot overwrite another.
    Grant the application `PutItem` only; reading and deleting belong to someone else.
    """

    def __init__(self, client_factory: ClientFactory, table_name: str):
        self._client_factory = client_factory
        self._table_name = table_name

    async def record(self, event: AuditEvent) -> None:
        async with self._client_factory() as client:
            await client.put_item(
                TableName=self._table_name,
                Item=self._item(event),
                ConditionExpression="attribute_not_exists(pk)",
            )

    def _item(self, event: AuditEvent) -> dict[str, dict[str, str]]:
        fields = {
            "pk": self._partition(event),
            "sk": f"{event.at.isoformat()}#{uuid.uuid4()}",
            "action": event.action.value,
            "outcome": event.outcome.value,
            "method": event.method,
            "route": event.route,
        }
        optional = {
            "actor": event.actor,
            "cell_id": event.cell_id,
            "tenant_id": event.tenant_id,
            "detail": event.detail,
        }
        fields.update({name: value for name, value in optional.items() if value is not None})
        return {name: {"S": value} for name, value in fields.items()}

    def _partition(self, event: AuditEvent) -> str:
        if event.tenant_id is None:
            return UNSCOPED_PARTITION
        return namespaced_key(event.tenant_id, "audit")
