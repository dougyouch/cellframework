from typing import Any

from pydantic import BaseModel, ConfigDict


class ResourceSpec(BaseModel):
    """One concrete backing resource (a DB, an ES cluster, an SQS queue).

    Many cells may bind the same spec; pools are keyed on `id`, so they share.
    `options` is interpreted only by the ResourceKind registered for `type`.
    """

    model_config = ConfigDict(frozen=True)

    id: str
    type: str
    region: str
    url: str
    options: dict[str, Any]
