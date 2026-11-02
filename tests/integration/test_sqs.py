import uuid

import aioboto3
import pytest

from cells.context.cell_context import CellContext
from cells.pools.bulkheads import Bulkheads
from tests.builders import make_cell
from tests.integration.conftest import REGION, SQS_ENDPOINT, sqs_resource

pytestmark = pytest.mark.integration


@pytest.fixture
async def queue_urls():
    """Two queues, as two tenants' cells would each have their own."""
    names = [f"cells-test-{uuid.uuid4().hex[:8]}" for _ in range(2)]
    async with aioboto3.Session().client(
        "sqs", region_name=REGION, endpoint_url=SQS_ENDPOINT
    ) as admin:
        urls = [(await admin.create_queue(QueueName=name))["QueueUrl"] for name in names]
        yield urls
        for url in urls:
            await admin.delete_queue(QueueUrl=url)


def _context(cell_id: str, queue_url: str, pools) -> CellContext:
    resource = sqs_resource(f"queue-{cell_id}", queue_url)
    cell = make_cell(id=cell_id, region=REGION, resources={"sqs": resource})
    return CellContext(cell, pools, Bulkheads(acquire_timeout_seconds=5))


async def _send(ctx: CellContext, body: str) -> None:
    client = await ctx.client("sqs")
    await client.send_message(QueueUrl=ctx.cell.resource("sqs").url, MessageBody=body)


async def _receive(ctx: CellContext) -> list[str]:
    client = await ctx.client("sqs")
    response = await client.receive_message(
        QueueUrl=ctx.cell.resource("sqs").url, MaxNumberOfMessages=10, WaitTimeSeconds=1
    )
    return [message["Body"] for message in response.get("Messages", [])]


async def test_each_cell_reaches_its_own_queue_through_one_shared_client(pools, queue_urls):
    a = _context("a", queue_urls[0], pools)
    b = _context("b", queue_urls[1], pools)

    await _send(a, "for-a")
    await _send(b, "for-b")

    assert await _receive(a) == ["for-a"]
    assert await _receive(b) == ["for-b"]
    assert await a.client("sqs") is await b.client("sqs")
