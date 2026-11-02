from collections.abc import Sequence

from cells.audit.audit_event import AuditEvent
from cells.audit.cell_auditor import CellAuditor


class CompositeAuditor:
    """Records each event with every auditor in order, for example a database and a file.

    If one fails the error is raised and the later ones are skipped, so the request fails:
    an access recorded in only some places is better stopped than half-audited.
    """

    def __init__(self, auditors: Sequence[CellAuditor]):
        self._auditors = auditors

    async def record(self, event: AuditEvent) -> None:
        for auditor in self._auditors:
            await auditor.record(event)
