from sqlalchemy import String
from sqlalchemy.orm import Mapped, mapped_column


class TenantOwned:
    """Mixin for every table whose rows belong to one tenant of a shared database.

    The session guard filters reads and writes on `tenant_id`, so a model that holds tenant
    data and lacks this mixin is not protected.
    """

    tenant_id: Mapped[str] = mapped_column(String(64), index=True)
