"""Unit tests for Day 10: Structured Support Ticket Generation and Conversation Parsing."""

import pytest
from sqlalchemy.orm import Session

from src.core.database import TicketRecord
from src.modules.ticketing.generator import TicketGenerator
from src.modules.ticketing.models import ExtractedTicketData, IssueCategory
from src.modules.ticketing.parser import ConversationTicketParser


# --- 1. Full Conversation Extraction Tests ---

def test_extract_complete_conversation():
    """All entities extracted cleanly when customer provides complete details."""
    messages = [
        {"role": "user", "content": "Hello, my name is John Doe. I need help with my purchase."},
        {"role": "assistant", "content": "Hello John, could you please provide your order and contact details?"},
        {
            "role": "user",
            "content": (
                "My order ID is ORD-44921 for the Data Science Bootcamp. "
                "I paid online, but I'm getting error ERR-403-FORBIDDEN when accessing module 2. "
                "You can reach me at john.doe@example.com or +91 9876543210. "
                "Attached is my error screenshot error_dialog.png."
            ),
        },
    ]

    data = ConversationTicketParser.parse_conversation(messages)

    assert data.customer_name == "John Doe"
    assert data.customer_email == "john.doe@example.com"
    assert data.customer_phone == "+91 9876543210"
    assert data.order_id == "ORD-44921"
    assert data.product_name == "Data Science Bootcamp"
    assert data.error_code == "ERR-403-FORBIDDEN"
    assert "error_dialog.png" in data.evidence_files
    assert data.issue_category in [IssueCategory.COURSE_CONTENT, IssueCategory.TECHNICAL_ERROR]
    assert data.is_complete is True
    assert len(data.missing_mandatory_fields) == 0
    assert data.clarification_prompt is None


# --- 2. Missing Mandatory Information Tests ---

def test_missing_mandatory_name_requests_clarification():
    """Missing name should flag missing field and generate prompt."""
    transcript = (
        "User: My order ORD-12345 for Generative AI Course failed. Contact me at test@example.com."
    )
    data = ConversationTicketParser.parse_conversation(transcript)

    assert data.is_complete is False
    assert "customer_name" in data.missing_mandatory_fields
    assert "full name" in data.clarification_prompt


def test_missing_contact_details_requests_clarification():
    """Missing both email and phone should flag contact_details."""
    transcript = (
        "User: My name is Alice Smith. Order ORD-99881 for Power BI Masterclass is not working."
    )
    data = ConversationTicketParser.parse_conversation(transcript)

    assert data.is_complete is False
    assert "contact_details" in data.missing_mandatory_fields
    assert "email address or phone number" in data.clarification_prompt


def test_missing_order_and_product_requests_clarification():
    """Missing both order and product should flag order_or_product."""
    transcript = (
        "User: Hi, my name is Bob Martin. Email is bob@example.com. I have an issue with my course."
    )
    data = ConversationTicketParser.parse_conversation(transcript)

    assert data.is_complete is False
    assert "order_or_product" in data.missing_mandatory_fields
    assert "Order ID or the Course/Product name" in data.clarification_prompt


# --- 3. Incremental Clarification Loop Tests ---

def test_incremental_reply_resolves_missing_fields():
    """Initial missing fields should be resolved when customer provides clarification."""
    # Turn 1: Incomplete
    initial_msg = "User: My name is Sarah Connor. I have a problem with my course login."
    data1 = ConversationTicketParser.parse_conversation(initial_msg)
    assert data1.is_complete is False
    assert "contact_details" in data1.missing_mandatory_fields
    assert "order_or_product" in data1.missing_mandatory_fields

    # Turn 2: Customer provides email and order ID
    customer_reply = "My email is sarah@example.com and my order number is ORD-77123 for Generative AI Course."
    data2 = ConversationTicketParser.update_with_reply(data1, customer_reply)

    assert data2.customer_name == "Sarah Connor"
    assert data2.customer_email == "sarah@example.com"
    assert data2.order_id == "ORD-77123"
    assert data2.product_name == "Generative AI Course"
    assert data2.is_complete is True
    assert len(data2.missing_mandatory_fields) == 0


# --- 4. Issue Categorization Tests ---

@pytest.mark.parametrize(
    "text,expected_category",
    [
        ("I was double charged on my credit card invoice", IssueCategory.PAYMENT_BILLING),
        ("I want a refund for my payment immediately", IssueCategory.REFUND_REQUEST),
        ("Cannot login to portal, forgot password and otp not arriving", IssueCategory.ACCOUNT_ACCESS),
        ("When will I get my internship certificate and LOR?", IssueCategory.CERTIFICATE),
        ("The lecture video in module 3 is not playing", IssueCategory.COURSE_CONTENT),
        ("Server error HTTP 503 gateway timeout crash", IssueCategory.TECHNICAL_ERROR),
    ],
)
def test_issue_categorization(text, expected_category):
    category = ConversationTicketParser._classify_issue(text)
    assert category == expected_category


# --- 5. Ticket Generator Tests ---

def test_ticket_generator_pending_when_incomplete():
    """Incomplete ticket data must not create a ticket and must return PENDING status."""
    incomplete_data = ExtractedTicketData(
        customer_name="John",
        is_complete=False,
        missing_mandatory_fields=["contact_details", "order_or_product"],
        clarification_prompt="Please provide your contact details.",
    )

    res = TicketGenerator.generate_ticket(incomplete_data)
    assert res.status == "PENDING_CUSTOMER_INFO"
    assert res.ticket_number is None
    assert "contact_details" in res.missing_fields
    assert "Please provide" in res.clarification_prompt


def test_ticket_generator_creates_ticket_and_persists_in_db(db_session: Session):
    """Complete ticket data must create a TicketRecord in the database with a unique number."""
    complete_data = ExtractedTicketData(
        customer_name="David Miller",
        customer_email="david.miller@example.com",
        customer_phone="+91 9123456789",
        order_id="ORD-88123",
        product_name="Power BI Masterclass",
        issue_summary="Payment deducted twice for Power BI course",
        issue_category=IssueCategory.PAYMENT_BILLING,
        evidence_files=["invoice_receipt.pdf"],
        is_complete=True,
    )

    res = TicketGenerator.generate_ticket(complete_data, db_session=db_session)

    assert res.status == "CREATED"
    assert res.ticket_number is not None
    assert res.ticket_number.startswith("TICK-")
    assert res.handoff_summary is not None

    # Verify database persistence
    record = db_session.query(TicketRecord).filter_by(ticket_number=res.ticket_number).first()
    assert record is not None
    assert record.customer_name == "David Miller"
    assert record.order_id == "ORD-88123"
    assert record.routed_team == "billing_support"
    assert record.status == "open"
    assert record.priority == "P3"


def test_handoff_summary_masks_sensitive_data():
    """Customer email and phone in handoff summary must be masked for security."""
    complete_data = ExtractedTicketData(
        customer_name="Secure User",
        customer_email="confidential@example.com",
        customer_phone="9876543210",
        order_id="ORD-10001",
        product_name="Excel for Analytics",
        issue_summary="Card 4111 2222 3333 4444 charged twice",
        issue_category=IssueCategory.PAYMENT_BILLING,
        is_complete=True,
    )

    res = TicketGenerator.generate_ticket(complete_data)
    assert res.status == "CREATED"
    assert "confidential@example.com" not in res.handoff_summary
    assert "[MASKED_EMAIL]" in res.handoff_summary
    assert "4111 2222 3333 4444" not in res.handoff_summary
    assert "[MASKED_CARD]" in res.handoff_summary


def test_zero_hallucination_unprovided_fields_remain_none():
    """Unprovided fields must strictly remain None without invention."""
    minimal_transcript = "User: My name is Sam White. Email is sam@example.com. Product: Generative AI Course. Issue: Course not visible."
    data = ConversationTicketParser.parse_conversation(minimal_transcript)

    assert data.order_id is None
    assert data.customer_phone is None
    assert data.error_code is None
    assert len(data.evidence_files) == 0
    assert data.is_complete is True
