"""Unit tests for Day 15: 10-Message Context Retention, Session Isolation, 30m Expiry, and 24h Summary Restore."""

from datetime import datetime, timedelta, timezone
import pytest
from sqlalchemy.orm import Session

from src.core.database import MessageRecord, SessionRecord
from src.modules.conversation.session_manager import SessionManager


# --- 1. 10-Message Context Retention Tests ---

def test_retains_at_least_10_messages_and_entities():
    """Conversation context must retain at least 10 messages and preserve extracted entities."""
    mgr = SessionManager(min_context_messages=10)
    t0 = datetime(2026, 12, 1, 10, 0, tzinfo=timezone.utc)
    res = mgr.start_or_resume_session(customer_id="CUST-101", current_time=t0)
    sid = res.session.session_id

    # Turn 1 introduces order and product
    mgr.process_turn(sid, "Hi, my order is ORD-99182 for Data Science Bootcamp.", current_time=t0 + timedelta(minutes=1))
    mgr.record_assistant_reply(sid, "Hello! How can I assist with ORD-99182?", current_time=t0 + timedelta(minutes=1, seconds=5))

    # Add 10 more turns (total 12 messages)
    for i in range(2, 7):
        turn_t = t0 + timedelta(minutes=i)
        mgr.process_turn(sid, f"Follow-up question number {i} about the syllabus.", current_time=turn_t)
        mgr.record_assistant_reply(sid, f"Answer to follow-up {i}.", current_time=turn_t + timedelta(seconds=5))

    context = mgr.get_session_context(sid)
    assert len(context) >= 10

    session_state = mgr.get_session(sid)
    assert session_state.tracked_entities.get("order_id") == "ORD-99182"
    assert session_state.tracked_entities.get("product_name") == "Data Science Bootcamp"


def test_context_updates_when_customer_corrects_entity():
    """Revised order ID from customer correction must update the session's tracked entities."""
    mgr = SessionManager()
    t0 = datetime(2026, 12, 1, 10, 0, tzinfo=timezone.utc)
    sid = mgr.start_or_resume_session("CUST-CORR", current_time=t0).session.session_id

    mgr.process_turn(sid, "Check order ORD-11111 for Power BI Masterclass.", current_time=t0)
    assert mgr.get_session(sid).tracked_entities["order_id"] == "ORD-11111"

    mgr.process_turn(sid, "Actually, my order is ORD-99999, not ORD-11111.", current_time=t0 + timedelta(minutes=2))
    assert mgr.get_session(sid).tracked_entities["order_id"] == "ORD-99999"


# --- 2. Simultaneous Customer Session Isolation Tests ---

def test_simultaneous_customer_session_isolation():
    """Concurrent customer sessions must be strictly isolated with zero cross-contamination."""
    mgr = SessionManager()
    t0 = datetime(2026, 12, 1, 11, 0, tzinfo=timezone.utc)

    # Customer A (Spanish, Order ORD-10001)
    sess_a = mgr.start_or_resume_session("CUST-A", preferred_language="es", current_time=t0).session
    # Customer B (Hindi, Order ORD-20002)
    sess_b = mgr.start_or_resume_session("CUST-B", preferred_language="hi", current_time=t0).session

    assert sess_a.session_id != sess_b.session_id

    mgr.process_turn(sess_a.session_id, "Hola, mi pedido es ORD-10001 para Power BI Masterclass.", current_time=t0 + timedelta(minutes=1))
    mgr.process_turn(sess_b.session_id, "Mera order ORD-20002 hai Generative AI Course ke liye.", current_time=t0 + timedelta(minutes=1))

    ctx_a = mgr.get_session_context(sess_a.session_id)
    ctx_b = mgr.get_session_context(sess_b.session_id)

    assert len(ctx_a) == 1
    assert len(ctx_b) == 1
    assert mgr.get_session(sess_a.session_id).tracked_entities["order_id"] == "ORD-10001"
    assert mgr.get_session(sess_b.session_id).tracked_entities["order_id"] == "ORD-20002"
    assert "ORD-20002" not in ctx_a[0].content
    assert "ORD-10001" not in ctx_b[0].content


# --- 3. 30-Minute Inactivity Timeout Tests ---

def test_session_expires_after_30_minutes_inactivity():
    """Active session must end automatically after 30 minutes of inactivity."""
    mgr = SessionManager(inactivity_timeout_minutes=30)
    t0 = datetime(2026, 12, 1, 10, 0, tzinfo=timezone.utc)

    sid = mgr.start_or_resume_session("CUST-IDLE", current_time=t0).session.session_id
    mgr.process_turn(sid, "Need help with order ORD-55555.", current_time=t0 + timedelta(minutes=5))

    # At +20 minutes (within 30m limit since last turn at +5m -> 15m idle): still active
    expired_early = mgr.expire_inactive_sessions(current_time=t0 + timedelta(minutes=20))
    assert sid not in expired_early
    assert mgr.get_session(sid).is_active is True

    # At +36 minutes (31m idle since last turn at +5m): expires!
    expired_late = mgr.expire_inactive_sessions(current_time=t0 + timedelta(minutes=36))
    assert sid in expired_late
    ended_session = mgr.get_session(sid)
    assert ended_session.is_active is False
    assert ended_session.summary is not None
    assert "ORD-55555" in ended_session.summary

    # Attempting to send a message to the expired session raises TimeoutError
    with pytest.raises(TimeoutError):
        mgr.process_turn(sid, "Hello, still there?", current_time=t0 + timedelta(minutes=40))


# --- 4. 24-Hour Summary Restoration vs New Session Tests ---

def test_restore_summary_when_returning_within_24_hours():
    """Customer returning after 30m timeout but within 24 hours restores conversation summary."""
    mgr = SessionManager(inactivity_timeout_minutes=30, restore_window_hours=24)
    t0 = datetime(2026, 12, 1, 9, 0, tzinfo=timezone.utc)

    res1 = mgr.start_or_resume_session("CUST-RET", current_time=t0)
    sid1 = res1.session.session_id
    mgr.process_turn(
        sid1,
        "I paid ₹4,999.00 on card 4111 2222 3333 4444 for order ORD-77889.",
        current_time=t0 + timedelta(minutes=2),
    )

    # Customer returns 5 hours later (after 30m inactivity, but within 24h restore window)
    t_return = t0 + timedelta(hours=5)
    res2 = mgr.start_or_resume_session("CUST-RET", current_time=t_return)

    assert res2.status == "RESTORED_WITH_SUMMARY"
    assert res2.previous_session_id == sid1
    assert res2.session.session_id != sid1
    assert res2.session.restored_from_session_id == sid1
    assert res2.restored_summary is not None
    assert "ORD-77889" in res2.restored_summary
    # PII must remain masked in restored summary
    assert "4111 2222 3333 4444" not in res2.restored_summary
    assert "[MASKED_CARD]" in res2.restored_summary
    # Old session must now be inactive
    assert mgr.get_session(sid1).is_active is False


def test_new_session_when_returning_after_24_hours():
    """Customer returning after >24 hours starts a brand new session without restoring summary."""
    mgr = SessionManager(inactivity_timeout_minutes=30, restore_window_hours=24)
    t0 = datetime(2026, 12, 1, 9, 0, tzinfo=timezone.utc)

    res1 = mgr.start_or_resume_session("CUST-OLD", current_time=t0)
    sid1 = res1.session.session_id
    mgr.process_turn(sid1, "Checking my order ORD-12345.", current_time=t0 + timedelta(minutes=1))

    # Customer returns 25 hours later
    t_late = t0 + timedelta(hours=25)
    res2 = mgr.start_or_resume_session("CUST-OLD", current_time=t_late)

    assert res2.status == "EXPIRED_NEW_SESSION"
    assert res2.session.session_id != sid1
    assert res2.restored_summary is None
    assert res2.session.restored_from_session_id is None
    assert len(mgr.get_session_context(res2.session.session_id)) == 0


def test_resume_active_session_within_30_minutes():
    """Returning within 30 minutes resumes the same active session seamlessly."""
    mgr = SessionManager(inactivity_timeout_minutes=30)
    t0 = datetime(2026, 12, 1, 12, 0, tzinfo=timezone.utc)

    res1 = mgr.start_or_resume_session("CUST-ACT", current_time=t0)
    mgr.process_turn(res1.session.session_id, "Question about Python for AI.", current_time=t0 + timedelta(minutes=5))

    res2 = mgr.start_or_resume_session("CUST-ACT", current_time=t0 + timedelta(minutes=15))
    assert res2.status == "RESUMED_ACTIVE"
    assert res2.session.session_id == res1.session.session_id


# --- 5. Configurability & Database Persistence Tests ---

def test_configurable_timings_and_thresholds():
    """Languages, thresholds, and session timings can be configured dynamically."""
    mgr = SessionManager(
        inactivity_timeout_minutes=10,
        restore_window_hours=12,
        min_context_messages=12,
        confidence_threshold=0.75,
        supported_languages=["en", "hi"],
    )
    assert mgr.inactivity_timeout_minutes == 10
    assert mgr.restore_window_hours == 12
    assert mgr.min_context_messages == 12

    mgr.update_configuration(inactivity_timeout_minutes=45, restore_window_hours=48)
    assert mgr.inactivity_timeout_minutes == 45
    assert mgr.restore_window_hours == 48


def test_session_and_messages_persisted_to_database(db_session: Session):
    """Session lifecycle and turns persist cleanly to SQLite via SQLAlchemy models."""
    mgr = SessionManager()
    t0 = datetime(2026, 12, 1, 14, 0, tzinfo=timezone.utc)

    res = mgr.start_or_resume_session("CUST-DB", current_time=t0, db_session=db_session)
    sid = res.session.session_id

    mgr.process_turn(sid, "Hello, my order ORD-67890 needs attention.", current_time=t0 + timedelta(minutes=1), db_session=db_session)
    mgr.record_assistant_reply(sid, "Looking into ORD-67890 right away.", current_time=t0 + timedelta(minutes=2), db_session=db_session)
    mgr.end_session(sid, current_time=t0 + timedelta(minutes=5), db_session=db_session)

    db_rec = db_session.query(SessionRecord).filter_by(id=sid).first()
    assert db_rec is not None
    assert db_rec.customer_id == "CUST-DB"
    assert db_rec.is_active is False
    assert "ORD-67890" in db_rec.summary

    msgs = db_session.query(MessageRecord).filter_by(session_id=sid).all()
    assert len(msgs) == 2
