from pydantic import BaseModel, ConfigDict, model_validator

from cells.model.resource_spec import ResourceSpec


class Cell(BaseModel):
    model_config = ConfigDict(frozen=True)

    id: str
    region: str
    db_concurrency: int
    resources: dict[str, ResourceSpec]  # keyed by resource type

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
