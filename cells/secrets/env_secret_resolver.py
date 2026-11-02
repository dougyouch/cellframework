import os
from collections.abc import Mapping

from cells.secrets.secret_resolver import SecretNotFoundError


class EnvSecretResolver:
    """Reads secrets from environment variables, for local development and simple deployments."""

    def __init__(self, environ: Mapping[str, str] = os.environ):
        self._environ = environ

    async def resolve(self, reference: str) -> str:
        try:
            return self._environ[reference]
        except KeyError:
            raise SecretNotFoundError(reference) from None
