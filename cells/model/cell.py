from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from cells.model.resource_spec import ResourceSpec
from cells.rls.tenant_setting import TENANT_SETTING_PATTERN
from cells.tenancy.identifier import ensure_safe_identifier


class Cell(BaseModel):
    model_config = ConfigDict(frozen=True)

    id: str
    region: str
    db_concurrency: int
    resources: dict[str, ResourceSpec]  # keyed by resource type
    # Set when the cell's PostgreSQL database enforces row-level security on this setting
    # (see `row_level_security_statements`). None leaves filtering to the ORM tenant guard.
    tenant_setting: str | None = Field(default=None, pattern=TENANT_SETTING_PATTERN)

    @field_validator("id")
    @classmethod
    def _id_is_safe_in_keys_and_paths(cls, value: str) -> str:
        return ensure_safe_identifier("cell", value)

    @model_validator(mode="after")
    def _resources_stay_in_cell_region(self) -> "Cell":
        foreign = sorted(r.id for r in self.resources.values() if r.region != self.region)
        if foreign:
            raise ValueError(
                f"cell {self.id} ({self.region}) is bound to resources in another region: {foreign}"
            )
        return self

    def resource(self, resource_type: str) -> ResourceSpec:
        return self.resources[resource_type]
