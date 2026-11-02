"""Builds aioboto3 clients. Needs the `aws` extra: pip install 'cells[aws]'."""

from collections.abc import Callable
from contextlib import AbstractAsyncContextManager
from typing import Any

import aioboto3

ClientFactory = Callable[[], AbstractAsyncContextManager[Any]]


def aws_client_factory(service: str, region: str, endpoint_url: str | None) -> ClientFactory:
    """A factory the adapters call to get a client, so tests can hand them a fake instead."""
    return lambda: aioboto3.Session().client(service, region_name=region, endpoint_url=endpoint_url)
