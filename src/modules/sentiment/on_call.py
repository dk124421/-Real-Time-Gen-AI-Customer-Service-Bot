"""After-hours dispatcher: on-call queue for urgent/critical complaints vs next-working-day queue for normal complaints."""

from dataclasses import dataclass
from datetime import datetime
from typing import Optional

from src.core.config import get_settings
from src.modules.sentiment.escalation import EscalationDecision


@dataclass
class DispatchDecision:
    """Outcome of queue dispatching based on business hours and urgency."""
    status: str  # "DISPATCHED_TO_AGENT", "AFTER_HOURS_ON_CALL", "SCHEDULED_NEXT_WORKING_DAY"
    target_queue: str  # "human_agent_queue", "on_call_queue", "scheduled_next_working_day"
    is_after_hours: bool
    customer_notification: str
    dispatch_note: str

    def to_dict(self):
        """Convert dispatch decision to dictionary."""
        return {
            "status": self.status,
            "target_queue": self.target_queue,
            "is_after_hours": self.is_after_hours,
            "customer_notification": self.customer_notification,
            "dispatch_note": self.dispatch_note,
        }


class OnCallDispatcher:
    """Dispatches escalated complaints according to business hours schedule and urgency."""

    @classmethod
    def dispatch_escalation(
        cls,
        escalation: EscalationDecision,
        current_time: Optional[datetime] = None,
    ) -> DispatchDecision:
        """Route escalation into on-call queue or next-day queue if outside business hours."""
        settings = get_settings()
        now = current_time or datetime.now()
        is_business_hours = settings.is_within_business_hours(now)

        if is_business_hours:
            return DispatchDecision(
                status="DISPATCHED_TO_AGENT",
                target_queue="human_agent_queue",
                is_after_hours=False,
                customer_notification=(
                    "Your request has been escalated to our specialist team. "
                    "An agent will be with you shortly."
                ),
                dispatch_note="Dispatched to active daytime support queue within business hours.",
            )

        # After-hours handling
        is_urgent_or_critical = (
            escalation.priority == "P1"
            or escalation.activated_condition == "HIGH_RISK_DETECTED"
        )

        if is_urgent_or_critical:
            # Urgent complaints enter on-call emergency queue
            return DispatchDecision(
                status="AFTER_HOURS_ON_CALL",
                target_queue="on_call_queue",
                is_after_hours=True,
                customer_notification=(
                    "Your issue has been flagged as critical/urgent. Outside our regular business hours, "
                    "this has been routed to our emergency on-call team for rapid response."
                ),
                dispatch_note="Urgent after-hours complaint routed to 24/7 on-call emergency queue.",
            )
        else:
            # Normal complaints are scheduled for the next working day
            return DispatchDecision(
                status="SCHEDULED_NEXT_WORKING_DAY",
                target_queue="scheduled_next_working_day",
                is_after_hours=True,
                customer_notification=(
                    "We have recorded your complaint. Our support specialists will review and resolve this "
                    "with priority on the next working day during business hours (9:00 AM - 6:00 PM)."
                ),
                dispatch_note="Standard after-hours complaint scheduled for next business day queue.",
            )
