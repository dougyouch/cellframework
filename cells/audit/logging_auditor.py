import logging

from cells.audit.audit_event import AuditEvent

logger = logging.getLogger("cells.audit")


class LoggingAuditor:
    """Writes each event as one JSON line to the `cells.audit` logger."""

    async def record(self, event: AuditEvent) -> None:
        logger.info(event.model_dump_json())
