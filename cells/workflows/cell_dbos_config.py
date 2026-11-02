from dbos import DBOSConfig

from cells.model.cell import Cell


def cell_dbos_config(app_name: str, cell: Cell) -> DBOSConfig:
    """The DBOS configuration for the one worker process that serves `cell`.

    The system database comes from the cell's own `dbos` resource, so a worker cannot be
    pointed at another cell's workflow state by passing it the wrong URL.
    """
    return DBOSConfig(
        name=f"{app_name}-{cell.id}",
        system_database_url=cell.resource("dbos").url,
        sys_db_pool_size=cell.resource("dbos").options["pool_size"],
    )
