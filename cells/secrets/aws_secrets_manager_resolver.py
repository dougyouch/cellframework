"""AWS Secrets Manager. Needs the `aws` extra: pip install 'cells[aws]'."""

import json

from cells.aws.client_factory import ClientFactory, aws_client_factory
from cells.secrets.secret_resolver import SecretNotFoundError


def secrets_manager_client_factory(region: str, endpoint_url: str | None) -> ClientFactory:
    return aws_client_factory("secretsmanager", region, endpoint_url)


class AwsSecretsManagerResolver:
    """`name` returns the whole secret string; `name#key` returns one key of a JSON secret."""

    def __init__(self, client_factory: ClientFactory):
        self._client_factory = client_factory

    async def resolve(self, reference: str) -> str:
        secret_id, _, key = reference.partition("#")
        async with self._client_factory() as client:
            try:
                response = await client.get_secret_value(SecretId=secret_id)
            except client.exceptions.ResourceNotFoundException:
                raise SecretNotFoundError(reference) from None
        value = response["SecretString"]
        return json.loads(value)[key] if key else value
