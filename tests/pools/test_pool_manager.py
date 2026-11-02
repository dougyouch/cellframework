import asyncio
import logging
from typing import Any

import pytest

from cells.model.resource_spec import ResourceSpec
from cells.pools.pool_manager import InsecureTransportError, PoolIdentityConflictError, PoolManager
from cells.pools.resource_kind import ResourceKind
from tests.builders import make_resource


class RecordingKind:
    def __init__(self):
        self.created: list[str] = []
        self.closed: list[Any] = []

    def kind(self, **overrides: Any) -> ResourceKind:
        fields: dict[str, Any] = {"is_encrypted": lambda spec: True}
        return ResourceKind(create=self._create, close=self._close, **{**fields, **overrides})

    async def _create(self, spec: ResourceSpec) -> object:
        self.created.append(spec.id)
        await asyncio.sleep(0)
        return object()

    async def _close(self, client: Any) -> None:
        self.closed.append(client)


async def test_same_resource_id_shares_one_client():
    recorder = RecordingKind()
    pools = PoolManager({"db": recorder.kind()})

    first = await pools.client(make_resource(id="db-1"))
    second = await pools.client(make_resource(id="db-1"))

    assert first is second
    assert recorder.created == ["db-1"]


async def test_different_resource_ids_get_separate_clients():
    pools = PoolManager({"db": RecordingKind().kind()})

    first = await pools.client(make_resource(id="db-1"))

    assert first is not await pools.client(make_resource(id="db-2"))


async def test_kind_can_share_one_client_across_resource_ids():
    recorder = RecordingKind()
    pools = PoolManager({"db": recorder.kind(pool_key=lambda spec: spec.region)})

    first = await pools.client(make_resource(id="queue-1", region="us"))
    second = await pools.client(make_resource(id="queue-2", region="us"))
    other_region = await pools.client(make_resource(id="queue-3", region="ca"))

    assert first is second
    assert first is not other_region
    assert recorder.created == ["queue-1", "queue-3"]


async def test_same_key_under_different_types_does_not_collide():
    pools = PoolManager({"db": RecordingKind().kind(), "es": RecordingKind().kind()})

    db = await pools.client(make_resource(id="x", type="db"))

    assert db is not await pools.client(make_resource(id="x", type="es"))


async def test_concurrent_first_use_creates_one_client():
    recorder = RecordingKind()
    pools = PoolManager({"db": recorder.kind()})

    clients = await asyncio.gather(*(pools.client(make_resource()) for _ in range(10)))

    assert recorder.created == ["db-1"]
    assert len({id(client) for client in clients}) == 1


async def test_same_id_with_different_connection_details_is_refused():
    pools = PoolManager({"db": RecordingKind().kind()})
    await pools.client(make_resource(id="db-1", url="mysql://tenant-a/phi"))

    with pytest.raises(PoolIdentityConflictError) as raised:
        await pools.client(make_resource(id="db-1", url="mysql://tenant-b/phi"))

    assert raised.value.resource_id == "db-1"


async def test_the_conflict_error_does_not_reveal_connection_details():
    pools = PoolManager({"db": RecordingKind().kind()})
    await pools.client(make_resource(id="db-1", url="mysql://root:hunter2@a/phi"))

    with pytest.raises(PoolIdentityConflictError) as raised:
        await pools.client(make_resource(id="db-1", url="mysql://root:hunter2@b/phi"))

    assert "hunter2" not in str(raised.value)


async def test_same_id_with_different_options_is_refused():
    pools = PoolManager({"db": RecordingKind().kind()})
    await pools.client(make_resource(options={"pool_size": 2}))

    with pytest.raises(PoolIdentityConflictError):
        await pools.client(make_resource(options={"pool_size": 50}))


async def test_a_kind_can_define_what_counts_as_the_same_connection():
    recorder = RecordingKind()
    kind = recorder.kind(pool_key=lambda spec: spec.region, identity=lambda spec: spec.region)
    pools = PoolManager({"db": kind})

    first = await pools.client(make_resource(id="queue-1", url="u1", region="us"))
    second = await pools.client(make_resource(id="queue-2", url="u2", region="us"))

    assert first is second


async def test_failed_creation_is_not_cached():
    attempts = []

    async def flaky_create(spec: ResourceSpec) -> object:
        attempts.append(spec.id)
        if len(attempts) == 1:
            raise ConnectionError("down")
        return object()

    async def close(client: Any) -> None:
        pass

    pools = PoolManager(
        {"db": ResourceKind(create=flaky_create, close=close, is_encrypted=lambda spec: True)}
    )

    with pytest.raises(ConnectionError):
        await pools.client(make_resource())
    await pools.client(make_resource())

    assert attempts == ["db-1", "db-1"]


async def test_close_closes_every_client_and_logs_failures(caplog):
    recorder = RecordingKind()

    async def failing_close(client: Any) -> None:
        raise RuntimeError("boom")

    failing = ResourceKind(
        create=recorder._create, close=failing_close, is_encrypted=lambda s: True
    )
    pools = PoolManager({"db": recorder.kind(), "es": failing})
    await pools.client(make_resource(id="es-1", type="es"))
    await pools.client(make_resource(id="db-1"))

    with caplog.at_level(logging.ERROR):
        await pools.close()

    assert len(recorder.closed) == 1
    assert "failed closing pool" in caplog.text


async def test_a_kind_that_cannot_vouch_for_encryption_is_refused():
    recorder = RecordingKind()
    pools = PoolManager({"db": ResourceKind(create=recorder._create, close=recorder._close)})

    with pytest.raises(InsecureTransportError) as error:
        await pools.client(make_resource(id="db-1"))

    assert (error.value.resource_id, error.value.resource_type) == ("db-1", "db")
    assert recorder.created == []


async def test_an_unencrypted_connection_is_refused_before_anything_is_built():
    recorder = RecordingKind()
    pools = PoolManager({"db": recorder.kind(is_encrypted=lambda spec: False)})

    with pytest.raises(InsecureTransportError):
        await pools.client(make_resource())

    assert recorder.created == []


async def test_encryption_can_be_waived_for_local_development():
    pools = PoolManager(
        {"db": RecordingKind().kind(is_encrypted=lambda s: False)}, require_encryption=False
    )

    assert await pools.client(make_resource()) is not None
