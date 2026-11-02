from typing import Any

from pydantic import BaseModel, ConfigDict, Field


class ResourceSpec(BaseModel):
    """One concrete backing resource (a DB, an ES cluster, an SQS queue).

    Many cells may bind the same spec; pools are keyed on `id`, so they share.
    `options` is interpreted only by the ResourceKind registered for `type`.
    `url` and `options` can carry credentials, so they are left out of `repr()`.
    """

    model_config = ConfigDict(frozen=True)

    id: str
    type: str
    region: str
    url: str = Field(repr=False)
    options: dict[str, Any] = Field(repr=False)
