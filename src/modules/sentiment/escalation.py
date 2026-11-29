"""Escalation engine: monitors repeated negative distress, high-risk complaints, and 15-minute stagnation timeouts."""

from dataclasses import dataclass, field
from datetime import datetime, timezone
import json
from typing import List, Optional
import uuid

from src.core.config import get_settings
from src.core.security import mask_sensitive_data
from src.modules.sentiment.high_risk import HighRiskAssessment, HighRiskDetector
from src.modules.sentiment.history import SentimentHistoryTracker
from src.modules.sentiment.models import ConversationSentimentState, SentimentType


@dataclass
class EscalationDecision:
    """Outcome of escalation rule evaluation."""
    is_escalated: bool
    escalation_id: Optional[str] = None
    reason: Optional[str] = None
    activated_condition: Optional[str] = None  # HIGH_RISK_DETECTED, REPEATED_NEGATIVE_MESSAGES, NEGATIVE_CONVERSATION_15M_TIMEOUT
    conversation_summary: str = ""
    priority: str = "P3"
    target_queue: str = "human_agent_queue"
    created_at: Optional[datetime] = None
    simulated_time_used: bool = False

    def to_dict(self):
        """Convert escalation decision to dictionary."""
        return {
            "is_escalated": self.is_escalated,
            "escalation_id": self.escalation_id,
            "reason": self.reason,
            "activated_condition": self.activated_condition,
            "conversation_summary": self.conversation_summary,
            "priority": self.priority,
            "target_queue": self.target_queue,
            "created_at": self.created_at.isoformat() if self.created_at else None,
            "simulated_time_used": self.simulated_time_used,
        }


class EscalationEngine:
    """Evaluates multi-turn sessions for high-risk flags, repeated negative messages, and 15-minute unresolved timeouts."""

    def __init__(self, timeout_minutes: Optional[int] = None, max_consecutive_neg: Optional[int] = None):
        settings = get_settings()
        self.timeout_minutes = timeout_minutes if timeout_minutes is not None else settings.negative_conversation_timeout_minutes
        self.max_consecutive_neg = max_consecutive_neg if max_consecutive_neg is not None else settings.max_consecutive_negative_messages

    def evaluate_escalation(
        self,
        latest_message: str,
        history_tracker: SentimentHistoryTracker,
        first_negative_timestamp: Optional[datetime] = None,
        current_time: Optional[datetime] = None,
        session_id: Optional[str] = None,
    ) -> EscalationDecision:
        """Evaluate whether the current interaction mandates an immediate escalation.

        Conditions:
        1. High-risk issue detected (account compromise, duplicate payment, legal threat, data breach).
        2. Repeated negative messages (consecutive negative/frustrated >= threshold).
        3. Negative conversation unresolved for >= 15 minutes.
        """
        now = current_time or datetime.now()
        is_simulated = current_time is not None

        # 1. High-Risk Threat Evaluation (Independent of tone / calm complaints)
        high_risk: HighRiskAssessment = HighRiskDetector.analyze(latest_message)
        if high_risk.is_high_risk:
            esc_id = f"ESC-{now.strftime('%Y%m%d')}-{uuid.uuid4().hex[:6].upper()}"
            calm_note = " (Calm High-Risk Complaint)" if high_risk.is_calm_complaint else ""
            reason = f"High-risk {high_risk.risk_type.value.replace('_', ' ')} detected{calm_note}: '{high_risk.matched_phrase}'."
            raw_summary = (
                f"Session: {session_id or 'anonymous'}. Condition: HIGH_RISK_DETECTED. "
                f"Risk Type: {high_risk.risk_type.value}. Latest Message: {latest_message}."
            )
            return EscalationDecision(
                is_escalated=True,
                escalation_id=esc_id,
                reason=reason,
                activated_condition="HIGH_RISK_DETECTED",
                conversation_summary=mask_sensitive_data(raw_summary),
                priority="P1",
                created_at=now,
                simulated_time_used=is_simulated,
            )

        state: ConversationSentimentState = history_tracker.get_state()

        # 2. Repeated Negative Messages Escalation
        if state.consecutive_negative_count >= self.max_consecutive_neg:
            esc_id = f"ESC-{now.strftime('%Y%m%d')}-{uuid.uuid4().hex[:6].upper()}"
            reason = (
                f"Repeated customer distress: {state.consecutive_negative_count} consecutive "
                f"negative/frustrated messages recorded."
            )
            raw_summary = (
                f"Session: {session_id or 'anonymous'}. Condition: REPEATED_NEGATIVE_MESSAGES. "
                f"Trajectory: {[s.value for s in state.trajectory]}. Latest: {latest_message}."
            )
            return EscalationDecision(
                is_escalated=True,
                escalation_id=esc_id,
                reason=reason,
                activated_condition="REPEATED_NEGATIVE_MESSAGES",
                conversation_summary=mask_sensitive_data(raw_summary),
                priority="P2",
                created_at=now,
                simulated_time_used=is_simulated,
            )

        # 3. 15-Minute Unresolved Negative Conversation Timeout
        if first_negative_timestamp is not None:
            elapsed_minutes = (now - first_negative_timestamp).total_seconds() / 60.0
            if elapsed_minutes >= self.timeout_minutes:
                # Escalation applies if conversation has not resolved positively
                if state.current_sentiment in [SentimentType.NEGATIVE, SentimentType.FRUSTRATED, SentimentType.SARCASTIC, SentimentType.URGENT]:
                    esc_id = f"ESC-{now.strftime('%Y%m%d')}-{uuid.uuid4().hex[:6].upper()}"
                    reason = (
                        f"Negative conversation unresolved for {elapsed_minutes:.1f} minutes "
                        f"(exceeds {self.timeout_minutes} minute SLA timeout)."
                    )
                    raw_summary = (
                        f"Session: {session_id or 'anonymous'}. Condition: NEGATIVE_CONVERSATION_15M_TIMEOUT. "
                        f"Elapsed: {elapsed_minutes:.1f}m >= {self.timeout_minutes}m. "
                        f"Sentiment: {state.current_sentiment.value}."
                    )
                    return EscalationDecision(
                        is_escalated=True,
                        escalation_id=esc_id,
                        reason=reason,
                        activated_condition="NEGATIVE_CONVERSATION_15M_TIMEOUT",
                        conversation_summary=mask_sensitive_data(raw_summary),
                        priority="P2",
                        created_at=now,
                        simulated_time_used=is_simulated,
                    )

        # No escalation triggered
        return EscalationDecision(
            is_escalated=False,
            created_at=now,
            simulated_time_used=is_simulated,
        )
