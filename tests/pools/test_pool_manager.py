from typing import Any

from cells.model.resource_spec import ResourceSpec
from cells.pools.pool_manager import PoolManager
from cells.pools.resource_kind import ResourceKind
from tests.builders import make_resource


class RecordingKind:
    def __init__(self):
        self.created: list[str] = []
        self.closed: list[Any] = []

    def kind(self) -> ResourceKind:
        return ResourceKind(create=self._create, close=self._close)

    def _create(self, spec: ResourceSpec) -> object:
        self.created.append(spec.id)
        return object()

    async def _close(self, client: Any) -> None:
        self.closed.append(client)


def test_same_resource_id_shares_one_client():
    recorder = RecordingKind()
    pools = PoolManager({"db": recorder.kind()})

    first = pools.client(make_resource(id="db-1"))
    second = pools.client(make_resource(id="db-1"))

    assert first is second
    assert recorder.created == ["db-1"]


def test_different_resource_ids_get_separate_clients():
    recorder = RecordingKind()
    pools = PoolManager({"db": recorder.kind()})

    assert pools.client(make_resource(id="db-1")) is not pools.client(make_resource(id="db-2"))


async def test_close_closes_every_client_even_if_one_fails():
    recorder = RecordingKind()

    async def failing_close(client: Any) -> None:
        raise RuntimeError("boom")

    pools = PoolManager(
        {"db": recorder.kind(), "es": ResourceKind(create=lambda s: object(), close=failing_close)}
    )
    pools.client(make_resource(id="es-1", type="es"))
    pools.client(make_resource(id="db-1"))

    await pools.close()

    assert len(recorder.closed) == 1
