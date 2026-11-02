from typing import Protocol


class SecretNotFoundError(Exception):
    """A secret reference named something the store does not hold."""

    def __init__(self, reference: str):
        super().__init__(f"no secret found for {reference!r}")
        self.reference = reference


class SecretsNotConfiguredError(Exception):
    """A resource refers to a secret but no SecretResolver was given to the PoolManager."""

    def __init__(self, reference: str):
        super().__init__(f"resource refers to secret {reference!r} but no SecretResolver is set")
        self.reference = reference


class SecretResolver(Protocol):
    """Turns a secret reference into its value: an environment variable, a secrets manager.

    A resource writes `${secret:REFERENCE}` in its url or options. The value is fetched when a
    client is built and is never stored on the `ResourceSpec`.
    """

    async def resolve(self, reference: str) -> str: ...
