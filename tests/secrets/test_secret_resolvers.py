import json
from contextlib import asynccontextmanager

import pytest

from cells.secrets.aws_secrets_manager_resolver import (
    AwsSecretsManagerResolver,
    secrets_manager_client_factory,
)
from cells.secrets.env_secret_resolver import EnvSecretResolver
from cells.secrets.secret_resolver import SecretNotFoundError, SecretsNotConfiguredError
from cells.secrets.unconfigured_secrets import UnconfiguredSecrets


async def test_env_secrets_come_from_the_environment():
    assert await EnvSecretResolver({"DB_PASSWORD": "hunter2"}).resolve("DB_PASSWORD") == "hunter2"


async def test_a_missing_env_secret_is_an_error_that_does_not_echo_the_environment():
    with pytest.raises(SecretNotFoundError) as error:
        await EnvSecretResolver({"OTHER": "x"}).resolve("DB_PASSWORD")

    assert error.value.reference == "DB_PASSWORD"
    assert "x" not in str(error.value).replace("DB_PASSWORD", "")


async def test_unconfigured_secrets_refuse_every_reference():
    with pytest.raises(SecretsNotConfiguredError):
        await UnconfiguredSecrets().resolve("anything")


class FakeSecretsManager:
    class exceptions:
        class ResourceNotFoundException(Exception):
            pass

    def __init__(self, secrets: dict[str, str]):
        self._secrets = secrets
        self.requested: list[str] = []

    async def get_secret_value(self, SecretId: str) -> dict[str, str]:
        self.requested.append(SecretId)
        if SecretId not in self._secrets:
            raise self.exceptions.ResourceNotFoundException(SecretId)
        return {"SecretString": self._secrets[SecretId]}


def _resolver(fake: FakeSecretsManager) -> AwsSecretsManagerResolver:
    @asynccontextmanager
    async def client():
        yield fake

    return AwsSecretsManagerResolver(client)


async def test_aws_returns_the_whole_secret_string():
    fake = FakeSecretsManager({"prod/db": "plain-password"})

    assert await _resolver(fake).resolve("prod/db") == "plain-password"
    assert fake.requested == ["prod/db"]


async def test_aws_returns_one_key_of_a_json_secret():
    fake = FakeSecretsManager({"prod/db": json.dumps({"user": "app", "password": "s3cret"})})

    assert await _resolver(fake).resolve("prod/db#password") == "s3cret"
    assert fake.requested == ["prod/db"]


async def test_aws_reports_a_missing_secret_by_reference():
    with pytest.raises(SecretNotFoundError) as error:
        await _resolver(FakeSecretsManager({})).resolve("prod/db#password")

    assert error.value.reference == "prod/db#password"


async def test_the_real_client_factory_builds_a_secrets_manager_client_for_the_region():
    factory = secrets_manager_client_factory("ca-central-1", "https://secrets.internal.example")

    async with factory() as client:
        assert client.meta.service_model.service_name == "secretsmanager"
        assert client.meta.region_name == "ca-central-1"
