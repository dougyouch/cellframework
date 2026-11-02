import pytest

from cells.pools.pool_manager import PoolManager
from cells.pools.resource_kind import ResourceKind
from cells.secrets.env_secret_resolver import EnvSecretResolver
from cells.secrets.secret_resolver import SecretNotFoundError, SecretsNotConfiguredError
from cells.secrets.spec_secrets import SpecSecrets
from tests.builders import make_resource

SECRETS = EnvSecretResolver({"PW": "hunter2", "USER": "app", "KEY": "k-123"})


async def test_tokens_in_the_url_and_nested_options_are_filled():
    spec = make_resource(
        url="postgresql://${secret:USER}:${secret:PW}@db.example/app",
        options={"api_key": "${secret:KEY}", "hosts": ["${secret:USER}"], "pool_size": 2},
    )

    resolved = await SpecSecrets(SECRETS).resolved(spec)

    assert resolved.url == "postgresql://app:hunter2@db.example/app"
    assert resolved.options == {"api_key": "k-123", "hosts": ["app"], "pool_size": 2}


async def test_the_original_spec_keeps_only_the_reference():
    spec = make_resource(url="postgresql://app:${secret:PW}@db.example/app")

    await SpecSecrets(SECRETS).resolved(spec)

    assert "hunter2" not in spec.url


async def test_a_spec_with_no_tokens_is_unchanged():
    spec = make_resource()

    assert await SpecSecrets(SECRETS).resolved(spec) == spec


async def test_an_unknown_reference_fails():
    spec = make_resource(url="x://${secret:MISSING}@h")

    with pytest.raises(SecretNotFoundError):
        await SpecSecrets(SECRETS).resolved(spec)


class _Recorder:
    def __init__(self):
        self.urls: list[str] = []

    async def create(self, spec):
        self.urls.append(spec.url)
        return object()

    async def close(self, client):
        pass

    def kind(self) -> ResourceKind:
        return ResourceKind(create=self.create, close=self.close, is_encrypted=lambda s: True)


async def test_the_pool_manager_builds_the_client_from_the_resolved_url():
    recorder = _Recorder()
    pools = PoolManager({"db": recorder.kind()}, secrets=SECRETS)

    await pools.client(make_resource(url="x://app:${secret:PW}@h/db"))

    assert recorder.urls == ["x://app:hunter2@h/db"]


async def test_pools_are_compared_by_reference_so_a_rotated_secret_does_not_conflict():
    first = _Recorder()
    pools = PoolManager({"db": first.kind()}, secrets=EnvSecretResolver({"PW": "one"}))
    spec = make_resource(url="x://app:${secret:PW}@h/db")

    assert await pools.client(spec) is await pools.client(spec)
    assert first.urls == ["x://app:one@h/db"]


async def test_a_reference_with_no_resolver_is_refused_before_anything_is_built():
    recorder = _Recorder()
    pools = PoolManager({"db": recorder.kind()})

    with pytest.raises(SecretsNotConfiguredError):
        await pools.client(make_resource(url="x://app:${secret:PW}@h/db"))

    assert recorder.urls == []


async def test_the_encryption_check_sees_the_resolved_url():
    recorder = _Recorder()
    kind = recorder.kind()._replace(is_encrypted=lambda spec: spec.url.startswith("https://"))
    pools = PoolManager({"db": kind}, secrets=EnvSecretResolver({"SCHEME": "https"}))

    await pools.client(make_resource(url="${secret:SCHEME}://h"))

    assert recorder.urls == ["https://h"]
