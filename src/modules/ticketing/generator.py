"""Ticket generation service: converts verified conversation data into database tickets and masked handoff summaries."""

from datetime import datetime, timezone
import json
from typing import Optional
import uuid

from sqlalchemy.orm import Session

from src.core.database import TicketRecord
from src.core.security import mask_sensitive_data
from src.modules.ticketing.models import ExtractedTicketData, IssueCategory, TicketGenerationResult
from src.modules.ticketing.parser import ConversationTicketParser


class TicketGenerator:
    """Manages the creation and persistence of support tickets from parsed customer conversation data."""

    TEAM_ROUTING_MAP = {
        IssueCategory.PAYMENT_BILLING: "billing_support",
        IssueCategory.REFUND_REQUEST: "billing_support",
        IssueCategory.ACCOUNT_ACCESS: "accounts_support",
        IssueCategory.CERTIFICATE: "operations_support",
        IssueCategory.COURSE_CONTENT: "academic_support",
        IssueCategory.TECHNICAL_ERROR: "technical_support",
        IssueCategory.GENERAL_INQUIRY: "general_support",
    }

    @classmethod
    def generate_ticket(
        cls,
        ticket_data: ExtractedTicketData,
        db_session: Optional[Session] = None,
        session_id: Optional[str] = None,
        initial_priority: str = "P3",
    ) -> TicketGenerationResult:
        """Create a structured support ticket if mandatory information is satisfied; otherwise return missing info requirements."""
        # 1. Check Completeness
        if not ticket_data.is_complete:
            return TicketGenerationResult(
                status="PENDING_CUSTOMER_INFO",
                missing_fields=ticket_data.missing_mandatory_fields,
                clarification_prompt=ticket_data.clarification_prompt,
            )

        # 2. Generate Unique Ticket Identifier
        date_str = datetime.now(timezone.utc).strftime("%Y%m%d")
        rand_suffix = uuid.uuid4().hex[:6].upper()
        ticket_number = f"TICK-{date_str}-{rand_suffix}"

        # 3. Determine Initial Routing Team
        routed_team = cls.TEAM_ROUTING_MAP.get(
            ticket_data.issue_category, "general_support"
        )

        # 4. Generate Masked Handoff Summary
        raw_handoff = (
            f"=== SUPPORT TICKET HANDOFF ===\n"
            f"Ticket Number: {ticket_number}\n"
            f"Customer Name: {ticket_data.customer_name or 'N/A'}\n"
            f"Email: {ticket_data.customer_email or 'N/A'}\n"
            f"Phone: {ticket_data.customer_phone or 'N/A'}\n"
            f"Order ID: {ticket_data.order_id or 'N/A'}\n"
            f"Product: {ticket_data.product_name or 'N/A'}\n"
            f"Category: {ticket_data.issue_category.value}\n"
            f"Routed Team: {routed_team}\n"
            f"Priority: {initial_priority}\n"
            f"Issue Summary: {ticket_data.issue_summary or 'N/A'}\n"
            f"Error Code: {ticket_data.error_code or 'None'}\n"
            f"Evidence Files: {', '.join(ticket_data.evidence_files) if ticket_data.evidence_files else 'None'}\n"
            f"=============================="
        )
        masked_handoff = mask_sensitive_data(raw_handoff)

        # 5. Persist TicketRecord to Database if session provided
        ticket_id = str(uuid.uuid4())
        if db_session is not None:
            ticket_record = TicketRecord(
                id=ticket_id,
                ticket_number=ticket_number,
                session_id=session_id,
                customer_name=ticket_data.customer_name,
                customer_email=ticket_data.customer_email,
                customer_phone=ticket_data.customer_phone,
                order_id=ticket_data.order_id,
                product_name=ticket_data.product_name,
                issue_summary=ticket_data.issue_summary or "Unresolved customer issue",
                evidence_files_json=json.dumps(ticket_data.evidence_files),
                priority=initial_priority,
                status="open",
                routed_team=routed_team,
                handoff_summary=masked_handoff,
            )
            db_session.add(ticket_record)
            db_session.commit()
            db_session.refresh(ticket_record)
            ticket_id = ticket_record.id

        return TicketGenerationResult(
            status="CREATED",
            ticket_id=ticket_id,
            ticket_number=ticket_number,
            handoff_summary=masked_handoff,
        )
