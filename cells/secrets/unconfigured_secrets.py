from cells.secrets.secret_resolver import SecretsNotConfiguredError


class UnconfiguredSecrets:
    """The default: a reference with nothing to resolve it fails instead of reaching a driver."""

    async def resolve(self, reference: str) -> str:
        raise SecretsNotConfiguredError(reference)
