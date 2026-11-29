"""Unit tests for Day 13: High-Risk Detection, Escalations, On-Call Queues, and Audit Logging."""

from datetime import datetime, timedelta
import json
import pytest
from sqlalchemy.orm import Session

from src.core.database import AuditLog
from src.modules.sentiment.audit import EscalationAuditLogger
from src.modules.sentiment.escalation import EscalationEngine
from src.modules.sentiment.high_risk import HighRiskDetector, HighRiskType
from src.modules.sentiment.history import SentimentHistoryTracker
from src.modules.sentiment.models import SentimentType
from src.modules.sentiment.on_call import OnCallDispatcher


# --- 1. High-Risk Threat Detection Tests ---

def test_high_risk_account_compromise():
    text = "Someone unauthorized logged into my account and changed my password!"
    res = HighRiskDetector.analyze(text)
    assert res.is_high_risk is True
    assert res.risk_type == HighRiskType.ACCOUNT_COMPROMISE
    assert res.severity == "critical"


def test_high_risk_duplicate_payment():
    text = "I checked my statement and I was charged twice for order ORD-99182."
    res = HighRiskDetector.analyze(text)
    assert res.is_high_risk is True
    assert res.risk_type == HighRiskType.DUPLICATE_PAYMENT


def test_high_risk_legal_threat():
    text = "If I do not receive my refund immediately, my lawyer will file a complaint in consumer court."
    res = HighRiskDetector.analyze(text)
    assert res.is_high_risk is True
    assert res.risk_type == HighRiskType.LEGAL_THREAT


def test_calm_high_risk_complaint():
    """Polite or neutral messages about critical exposure must still be flagged as high risk."""
    calm_text = "Good morning. I noticed that my card was charged twice for order ORD-12345. Thank you for your help."
    res = HighRiskDetector.analyze(calm_text)

    assert res.is_high_risk is True
    assert res.risk_type == HighRiskType.DUPLICATE_PAYMENT
    assert res.is_calm_complaint is True
    assert res.sentiment_detected in [SentimentType.NEUTRAL, SentimentType.POSITIVE]


# --- 2. Escalation Trigger Engine Tests ---

def test_escalation_trigger_high_risk():
    engine = EscalationEngine()
    tracker = SentimentHistoryTracker()
    tracker.add_message("Hello, how are you?")

    msg = "I suspect my account was compromised, unknown login detected."
    tracker.add_message(msg)

    decision = engine.evaluate_escalation(msg, tracker)
    assert decision.is_escalated is True
    assert decision.activated_condition == "HIGH_RISK_DETECTED"
    assert decision.priority == "P1"
    assert decision.escalation_id is not None
    assert decision.reason is not None


def test_escalation_trigger_repeated_negative():
    engine = EscalationEngine(max_consecutive_neg=2)
    tracker = SentimentHistoryTracker(max_consecutive_negative=2)

    tracker.add_message("The video link is broken.")  # Negative 1
    msg2 = "Nobody answers my queries, this is terrible support."  # Negative 2
    tracker.add_message(msg2)

    decision = engine.evaluate_escalation(msg2, tracker)
    assert decision.is_escalated is True
    assert decision.activated_condition == "REPEATED_NEGATIVE_MESSAGES"
    assert decision.priority == "P2"
    assert "consecutive negative" in decision.reason


def test_escalation_trigger_15m_stagnation_timeout():
    """Negative conversation unresolved for >15 minutes must trigger automatic escalation."""
    engine = EscalationEngine(timeout_minutes=15)
    tracker = SentimentHistoryTracker()
    msg = "Still waiting for course access, nothing is working."
    tracker.add_message(msg)

    first_negative_t = datetime(2026, 11, 29, 10, 0)
    # Simulated time 16 minutes later
    simulated_now = datetime(2026, 11, 29, 10, 16)

    decision = engine.evaluate_escalation(
        latest_message=msg,
        history_tracker=tracker,
        first_negative_timestamp=first_negative_t,
        current_time=simulated_now,
    )

    assert decision.is_escalated is True
    assert decision.activated_condition == "NEGATIVE_CONVERSATION_15M_TIMEOUT"
    assert decision.priority == "P2"
    assert decision.simulated_time_used is True
    assert "16.0 minutes" in decision.reason


def test_no_escalation_for_healthy_positive_conversation():
    engine = EscalationEngine()
    tracker = SentimentHistoryTracker()
    msg = "Thank you so much, everything is working smoothly now!"
    tracker.add_message(msg)

    decision = engine.evaluate_escalation(msg, tracker)
    assert decision.is_escalated is False
    assert decision.escalation_id is None


# --- 3. After-Hours On-Call Dispatcher Tests ---

def test_dispatch_within_business_hours():
    engine = EscalationEngine()
    tracker = SentimentHistoryTracker()
    msg = "Charged twice for order ORD-11111."
    decision = engine.evaluate_escalation(msg, tracker)

    # Monday at 11:00 AM (business hours)
    working_time = datetime(2026, 11, 30, 11, 0)
    dispatch = OnCallDispatcher.dispatch_escalation(decision, current_time=working_time)

    assert dispatch.status == "DISPATCHED_TO_AGENT"
    assert dispatch.target_queue == "human_agent_queue"
    assert dispatch.is_after_hours is False


def test_dispatch_after_hours_urgent_high_risk():
    """Urgent/high-risk complaints outside business hours must enter on_call_queue."""
    engine = EscalationEngine()
    tracker = SentimentHistoryTracker()
    msg = "My account was hacked and unauthorized charges made."
    decision = engine.evaluate_escalation(msg, tracker)

    # Sunday at 15:00 (weekend / after-hours)
    weekend_time = datetime(2026, 11, 29, 15, 0)
    dispatch = OnCallDispatcher.dispatch_escalation(decision, current_time=weekend_time)

    assert dispatch.status == "AFTER_HOURS_ON_CALL"
    assert dispatch.target_queue == "on_call_queue"
    assert dispatch.is_after_hours is True
    assert "emergency on-call" in dispatch.customer_notification


def test_dispatch_after_hours_normal_complaint():
    """Standard negative complaints outside business hours are scheduled for next working day."""
    engine = EscalationEngine(max_consecutive_neg=1)
    tracker = SentimentHistoryTracker(max_consecutive_negative=1)
    msg = "Video resolution is poor in module 1."
    tracker.add_message(msg)
    decision = engine.evaluate_escalation(msg, tracker)

    # Sunday at 20:00 (after-hours)
    night_time = datetime(2026, 11, 29, 20, 0)
    dispatch = OnCallDispatcher.dispatch_escalation(decision, current_time=night_time)

    assert dispatch.status == "SCHEDULED_NEXT_WORKING_DAY"
    assert dispatch.target_queue == "scheduled_next_working_day"
    assert dispatch.is_after_hours is True
    assert "next working day" in dispatch.customer_notification


# --- 4. Escalation Audit Logging Tests ---

def test_escalation_audit_logging_to_db(db_session: Session):
    """Every escalation must record reason, activated condition, and masked summary in the database."""
    engine = EscalationEngine()
    tracker = SentimentHistoryTracker()
    msg = "Customer card 4111 2222 3333 4444 charged twice for order ORD-99182."
    tracker.add_message(msg)

    working_time = datetime(2026, 11, 30, 11, 0)
    decision = engine.evaluate_escalation(msg, tracker, session_id="sess-12345", current_time=working_time)
    dispatch = OnCallDispatcher.dispatch_escalation(decision, current_time=working_time)

    audit_entry = EscalationAuditLogger.log_escalation(db_session, decision, dispatch)

    assert audit_entry is not None
    assert audit_entry.event_type == "ESCALATION"
    assert audit_entry.severity == "critical"

    # Verify JSON structure
    details = json.loads(audit_entry.details_json)
    assert details["escalation_id"] == decision.escalation_id
    assert details["activated_condition"] == "HIGH_RISK_DETECTED"
    assert details["target_queue"] == "human_agent_queue"
    assert "4111 2222 3333 4444" not in details["conversation_summary"]
    assert "[MASKED_CARD]" in details["conversation_summary"]

    # Verify persistence in database query
    stored = db_session.query(AuditLog).filter_by(id=audit_entry.id).first()
    assert stored is not None
    assert stored.event_type == "ESCALATION"
