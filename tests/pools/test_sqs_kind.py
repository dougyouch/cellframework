import pytest

from cells.pools.pool_manager import InsecureTransportError, PoolIdentityConflictError, PoolManager
from cells.pools.sqs_kind import SQS_KIND
from tests.builders import make_resource


def _queue(resource_id: str, region: str = "us-east-1", endpoint_url: str | None = None):
    return make_resource(
        id=resource_id,
        type="sqs",
        region=region,
        url=f"https://sqs.{region}.amazonaws.com/123456789012/{resource_id}",
        options={"endpoint_url": endpoint_url, "max_pool_connections": 5},
    )


async def test_queues_in_one_region_share_a_client():
    pools = PoolManager({"sqs": SQS_KIND})

    first = await pools.client(_queue("tenant-a"))
    second = await pools.client(_queue("tenant-b"))

    assert first is second
    await pools.close()


async def test_a_different_pool_size_for_the_same_endpoint_is_refused():
    pools = PoolManager({"sqs": SQS_KIND})
    await pools.client(_queue("tenant-a"))
    other = _queue("tenant-b").model_copy(
        update={"options": {"endpoint_url": None, "max_pool_connections": 50}}
    )

    with pytest.raises(PoolIdentityConflictError):
        await pools.client(other)
    await pools.close()


async def test_other_regions_and_endpoints_get_their_own_client():
    pools = PoolManager({"sqs": SQS_KIND}, require_encryption=False)

    base = await pools.client(_queue("tenant-a"))
    other_region = await pools.client(_queue("tenant-b", region="ca-central-1"))
    local = await pools.client(_queue("tenant-c", endpoint_url="http://localhost:9324"))

    assert len({id(base), id(other_region), id(local)}) == 3
    await pools.close()


async def test_a_plain_http_endpoint_is_refused_but_https_and_aws_are_allowed():
    pools = PoolManager({"sqs": SQS_KIND})

    with pytest.raises(InsecureTransportError):
        await pools.client(_queue("tenant-a", endpoint_url="http://localhost:9324"))

    await pools.client(_queue("tenant-b", endpoint_url="https://sqs.internal.example"))
    await pools.client(_queue("tenant-c"))
    await pools.close()
