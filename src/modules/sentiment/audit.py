"""Audit logger for recording escalations, activated conditions, and conversation summaries."""

from datetime import datetime
import json
import logging
from typing import Optional
import uuid

from sqlalchemy.orm import Session

from src.core.database import AuditLog
from src.modules.sentiment.escalation import EscalationDecision
from src.modules.sentiment.on_call import DispatchDecision

logger = logging.getLogger(__name__)


class EscalationAuditLogger:
    """Persists structured escalation audit trails to the database."""

    @classmethod
    def log_escalation(
        cls,
        db_session: Session,
        escalation: EscalationDecision,
        dispatch: Optional[DispatchDecision] = None,
    ) -> Optional[AuditLog]:
        """Record an escalation event with mandatory reason, activated condition, and masked summary."""
        if not escalation.is_escalated:
            return None

        severity = "critical" if escalation.priority == "P1" else "warning"

        details = {
            "escalation_id": escalation.escalation_id,
            "reason": escalation.reason,
            "activated_condition": escalation.activated_condition,
            "conversation_summary": escalation.conversation_summary,
            "priority": escalation.priority,
            "target_queue": dispatch.target_queue if dispatch else escalation.target_queue,
            "dispatch_status": dispatch.status if dispatch else None,
            "is_after_hours": dispatch.is_after_hours if dispatch else False,
            "timestamp": escalation.created_at.isoformat() if escalation.created_at else datetime.utcnow().isoformat(),
            "simulated_time_used": escalation.simulated_time_used,
        }

        log_record = AuditLog(
            id=str(uuid.uuid4()),
            event_type="ESCALATION",
            severity=severity,
            details_json=json.dumps(details),
            created_at=escalation.created_at or datetime.utcnow(),
        )

        db_session.add(log_record)
        db_session.commit()
        db_session.refresh(log_record)

        logger.info(
            "Logged escalation %s (Condition: %s, Queue: %s)",
            escalation.escalation_id,
            escalation.activated_condition,
            details["target_queue"],
        )
        return log_record
