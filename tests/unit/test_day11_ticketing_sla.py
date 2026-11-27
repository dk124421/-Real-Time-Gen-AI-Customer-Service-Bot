"""Unit tests for Day 11: Priority Matrix, Skill Routing, Business Calendar SLA, and De-duplication."""

from datetime import datetime
import pytest

from src.core.database import TicketRecord
from src.modules.ticketing.deduplication import TicketDeduplicationManager
from src.modules.ticketing.models import ExtractedTicketData, IssueCategory
from src.modules.ticketing.priority import PriorityMatrix
from src.modules.ticketing.routing import SkillWorkloadRouter, SupportAgent
from src.modules.ticketing.sla import BusinessCalendarSLAEngine


# --- 1. Priority Calculation Matrix Tests ---

def test_priority_critical_or_high_risk():
    """High-risk issues or critical severity must trigger P1 with 2.0h SLA."""
    res = PriorityMatrix.calculate_priority(
        category=IssueCategory.PAYMENT_BILLING,
        severity="critical",
        is_high_risk=True,
    )
    assert res.priority == "P1"
    assert res.sla_hours == 2.0


def test_priority_high_severity():
    """High severity issues (e.g., payment dispute or technical outage) default to P2 with 6.0h SLA."""
    res = PriorityMatrix.calculate_priority(
        category=IssueCategory.PAYMENT_BILLING,
        severity="high",
        sentiment="neutral",
    )
    assert res.priority == "P2"
    assert res.sla_hours == 6.0


def test_priority_sentiment_escalation():
    """Frustrated or urgent sentiment on high severity should escalate to P1."""
    res = PriorityMatrix.calculate_priority(
        category=IssueCategory.TECHNICAL_ERROR,
        severity="high",
        sentiment="urgent",
    )
    assert res.priority == "P1"
    assert res.sla_hours == 2.0


def test_priority_waiting_time_escalation():
    """Long waiting time (>=24h) should escalate lower priority issues."""
    res = PriorityMatrix.calculate_priority(
        category=IssueCategory.COURSE_CONTENT,
        severity="medium",
        sentiment="neutral",
        waiting_time_hours=26.0,
    )
    assert res.priority in ["P1", "P2"]


def test_priority_low_severity_informational():
    """General inquiries with low severity should map to P4 (48.0h SLA)."""
    res = PriorityMatrix.calculate_priority(
        category=IssueCategory.GENERAL_INQUIRY,
        severity="low",
        sentiment="positive",
    )
    assert res.priority == "P4"
    assert res.sla_hours == 48.0


# --- 2. Skill- and Workload-Based Routing Tests ---

def test_routing_within_business_hours_assigns_least_loaded():
    """Route ticket during business hours to least loaded available specialist."""
    agent1 = SupportAgent(agent_id="A1", name="Alice", team="billing_support", current_active_tickets=3)
    agent2 = SupportAgent(agent_id="A2", name="Bob", team="billing_support", current_active_tickets=1)
    router = SkillWorkloadRouter([agent1, agent2])

    # Monday at 11:00 AM (business hours)
    working_time = datetime(2026, 11, 16, 11, 0)
    res = router.route_ticket(category=IssueCategory.PAYMENT_BILLING, submission_time=working_time)

    assert res.status == "ASSIGNED"
    assert res.assigned_agent_id == "A2"
    assert res.assigned_agent_name == "Bob"
    assert agent2.current_active_tickets == 2


def test_routing_all_agents_unavailable():
    """When all specialists are full or unavailable, ticket is queued with notification."""
    agent1 = SupportAgent(agent_id="A1", name="Alice", team="billing_support", is_available=False)
    agent2 = SupportAgent(agent_id="A2", name="Bob", team="billing_support", current_active_tickets=5, max_capacity=5)
    router = SkillWorkloadRouter([agent1, agent2])

    working_time = datetime(2026, 11, 16, 11, 0)
    res = router.route_ticket(category=IssueCategory.PAYMENT_BILLING, submission_time=working_time)

    assert res.status == "QUEUED_UNAVAILABLE"
    assert res.assigned_agent_id is None
    assert "currently unavailable" in res.routing_note


def test_routing_after_hours_normal_ticket():
    """Non-critical ticket submitted after hours is scheduled for next working day."""
    agent = SupportAgent(agent_id="A1", name="Alice", team="billing_support")
    router = SkillWorkloadRouter([agent])

    # Sunday at 14:00 (weekend / after-hours)
    weekend_time = datetime(2026, 11, 15, 14, 0)
    res = router.route_ticket(category=IssueCategory.PAYMENT_BILLING, priority="P3", submission_time=weekend_time)

    assert res.status == "SCHEDULED_NEXT_BUSINESS_DAY"
    assert res.is_after_hours is True


def test_routing_after_hours_critical_p1_ticket():
    """Critical P1 ticket submitted after hours routes to on-call emergency queue."""
    agent = SupportAgent(agent_id="A1", name="Alice", team="technical_support")
    router = SkillWorkloadRouter([agent])

    # Friday at 21:00 (after-hours)
    night_time = datetime(2026, 11, 20, 21, 0)
    res = router.route_ticket(category=IssueCategory.TECHNICAL_ERROR, priority="P1", submission_time=night_time)

    assert res.status == "AFTER_HOURS_ON_CALL"
    assert res.routed_team == "on_call_queue"
    assert res.is_after_hours is True


# --- 3. Business Calendar SLA Engine Tests ---

def test_sla_same_day_deadline():
    """6.0h SLA started Monday at 10:00 within 09:00-18:00 completes same day at 16:00."""
    engine = BusinessCalendarSLAEngine(
        business_hours_start="09:00",
        business_hours_end="18:00",
        business_days=[0, 1, 2, 3, 4],
    )
    start_t = datetime(2026, 11, 16, 10, 0)  # Monday
    deadline = engine.calculate_deadline(start_t, sla_hours=6.0)

    assert deadline == datetime(2026, 11, 16, 16, 0)


def test_sla_weekend_exclusion():
    """Friday 16:00 with 6.0h SLA skips Saturday and Sunday to complete Monday 13:00."""
    engine = BusinessCalendarSLAEngine(
        business_hours_start="09:00",
        business_hours_end="18:00",
        business_days=[0, 1, 2, 3, 4],
    )
    # Friday 16:00 (2 business hours remaining on Friday)
    start_t = datetime(2026, 11, 20, 16, 0)
    deadline = engine.calculate_deadline(start_t, sla_hours=6.0)

    # Remaining 4 hours roll over into Monday morning (09:00 to 13:00)
    assert deadline == datetime(2026, 11, 23, 13, 0)


def test_sla_holiday_exclusion():
    """If Monday is a configured holiday, SLA deadline rolls over to Tuesday."""
    engine = BusinessCalendarSLAEngine(
        business_hours_start="09:00",
        business_hours_end="18:00",
        business_days=[0, 1, 2, 3, 4],
        holidays=["2026-11-23"],  # Monday is holiday
    )
    start_t = datetime(2026, 11, 20, 16, 0)  # Friday 16:00
    deadline = engine.calculate_deadline(start_t, sla_hours=6.0)

    # Skips Sat (21), Sun (22), and Mon (23). Rolls into Tuesday (24) at 13:00.
    assert deadline == datetime(2026, 11, 24, 13, 0)


def test_sla_warning_and_breach_escalation():
    """75% consumption triggers warning; 100% consumption triggers breach and auto-escalation."""
    engine = BusinessCalendarSLAEngine(
        business_hours_start="09:00",
        business_hours_end="18:00",
        warning_threshold=0.75,
    )
    start_t = datetime(2026, 11, 16, 10, 0)  # Monday

    # 1. Healthy: 2 hours in on 6h SLA (33.3%)
    healthy_t = datetime(2026, 11, 16, 12, 0)
    st_healthy = engine.check_sla_status(start_t, healthy_t, sla_hours=6.0)
    assert st_healthy.is_warned is False
    assert st_healthy.is_breached is False
    assert st_healthy.should_escalate is False

    # 2. Warning: 4.8 hours in on 6h SLA (80% >= 75%)
    warning_t = datetime(2026, 11, 16, 14, 48)
    st_warn = engine.check_sla_status(start_t, warning_t, sla_hours=6.0)
    assert st_warn.is_warned is True
    assert st_warn.is_breached is False
    assert st_warn.should_escalate is False
    assert "SLA WARNING" in st_warn.status_summary

    # 3. Breach: 6.5 hours in on 6h SLA (108.3% >= 100%)
    breach_t = datetime(2026, 11, 16, 16, 30)
    st_breach = engine.check_sla_status(start_t, breach_t, sla_hours=6.0)
    assert st_breach.is_warned is True
    assert st_breach.is_breached is True
    assert st_breach.should_escalate is True
    assert "SLA BREACHED" in st_breach.status_summary


def test_sla_runtime_condition_updates():
    """Runtime updates to warning threshold or holidays take immediate effect."""
    engine = BusinessCalendarSLAEngine(
        business_hours_start="09:00",
        business_hours_end="18:00",
        warning_threshold=0.75,
    )
    start_t = datetime(2026, 11, 16, 10, 0)
    check_t = datetime(2026, 11, 16, 13, 0)  # 3h in (50%)

    # At 75% threshold, 50% is healthy
    st1 = engine.check_sla_status(start_t, check_t, sla_hours=6.0)
    assert st1.is_warned is False

    # Update threshold to 50% at runtime
    engine.update_sla_conditions(warning_threshold=0.50)
    st2 = engine.check_sla_status(start_t, check_t, sla_hours=6.0)
    assert st2.is_warned is True


# --- 4. Duplicate Detection and Issue Grouping Tests ---

def test_deduplication_exact_duplicate():
    """Identical order and issue from same customer should merge as duplicate."""
    existing_ticket = TicketRecord(
        id="t-1",
        ticket_number="TICK-20261116-A1B2",
        customer_email="john@example.com",
        order_id="ORD-99182",
        issue_summary="Payment failed on UPI transaction",
        status="open",
    )
    new_request = ExtractedTicketData(
        customer_email="john@example.com",
        order_id="ORD-99182",
        issue_summary="Payment failed on UPI transaction for course",
        issue_category=IssueCategory.PAYMENT_BILLING,
    )

    res = TicketDeduplicationManager.analyze_and_group(new_request, [existing_ticket])
    assert res.is_duplicate is True
    assert res.action == "DUPLICATE_MERGED"
    assert res.matched_ticket_number == "TICK-20261116-A1B2"
    assert "john@example.com" not in res.masked_handoff_summary
    assert "[MASKED_EMAIL]" in res.masked_handoff_summary


def test_deduplication_related_issue_grouped():
    """Same customer with a different issue on the same course should group under existing ticket."""
    existing_ticket = TicketRecord(
        id="t-1",
        ticket_number="TICK-20261116-A1B2",
        customer_email="john@example.com",
        product_name="Data Science Bootcamp",
        issue_summary="Access link expired",
        status="open",
    )
    new_request = ExtractedTicketData(
        customer_email="john@example.com",
        product_name="Data Science Bootcamp",
        issue_summary="Video player black screen error in module 2",
        issue_category=IssueCategory.COURSE_CONTENT,
    )

    res = TicketDeduplicationManager.analyze_and_group(new_request, [existing_ticket])
    assert res.is_duplicate is False
    assert res.is_related is True
    assert res.action == "GROUPED_AS_RELATED"
    assert res.group_id == "TICK-20261116-A1B2"


def test_deduplication_unrelated_issue_separated():
    """Same customer with distinct product and order should create a separate ticket."""
    existing_ticket = TicketRecord(
        id="t-1",
        ticket_number="TICK-20261116-A1B2",
        customer_email="john@example.com",
        product_name="Data Science Bootcamp",
        order_id="ORD-11111",
        issue_summary="Access link expired",
        status="open",
    )
    new_request = ExtractedTicketData(
        customer_email="john@example.com",
        product_name="Power BI Masterclass",
        order_id="ORD-22222",
        issue_summary="Where is my completion certificate?",
        issue_category=IssueCategory.CERTIFICATE,
    )

    res = TicketDeduplicationManager.analyze_and_group(new_request, [existing_ticket])
    assert res.is_duplicate is False
    assert res.is_related is False
    assert res.action == "CREATE_SEPARATE"
