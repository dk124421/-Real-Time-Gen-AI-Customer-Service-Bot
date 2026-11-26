"""Data structures and models for structured support ticket extraction and generation."""

from dataclasses import dataclass, field
from enum import Enum
from typing import Any, Dict, List, Optional


class IssueCategory(str, Enum):
    """Broad categories for customer support issues."""
    PAYMENT_BILLING = "payment_billing"
    ACCOUNT_ACCESS = "account_access"
    COURSE_CONTENT = "course_content"
    CERTIFICATE = "certificate"
    TECHNICAL_ERROR = "technical_error"
    REFUND_REQUEST = "refund_request"
    GENERAL_INQUIRY = "general_inquiry"


@dataclass
class ExtractedTicketData:
    """Structured information extracted from an unresolved customer conversation."""
    customer_name: Optional[str] = None
    customer_email: Optional[str] = None
    customer_phone: Optional[str] = None
    order_id: Optional[str] = None
    product_name: Optional[str] = None
    issue_summary: Optional[str] = None
    issue_category: IssueCategory = IssueCategory.GENERAL_INQUIRY
    error_code: Optional[str] = None
    evidence_files: List[str] = field(default_factory=list)
    missing_mandatory_fields: List[str] = field(default_factory=list)
    is_complete: bool = False
    clarification_prompt: Optional[str] = None
    raw_transcript: str = ""

    def to_dict(self) -> Dict[str, Any]:
        """Convert extracted ticket data to dictionary."""
        return {
            "customer_name": self.customer_name,
            "customer_email": self.customer_email,
            "customer_phone": self.customer_phone,
            "order_id": self.order_id,
            "product_name": self.product_name,
            "issue_summary": self.issue_summary,
            "issue_category": self.issue_category.value,
            "error_code": self.error_code,
            "evidence_files": self.evidence_files,
            "missing_mandatory_fields": self.missing_mandatory_fields,
            "is_complete": self.is_complete,
            "clarification_prompt": self.clarification_prompt,
        }


@dataclass
class TicketGenerationResult:
    """Result of attempting to generate a support ticket from conversation data."""
    status: str  # "CREATED", "PENDING_CUSTOMER_INFO", "FAILED"
    ticket_id: Optional[str] = None
    ticket_number: Optional[str] = None
    missing_fields: List[str] = field(default_factory=list)
    clarification_prompt: Optional[str] = None
    handoff_summary: Optional[str] = None
    error: Optional[str] = None

    def to_dict(self) -> Dict[str, Any]:
        """Convert ticket result to dictionary."""
        return {
            "status": self.status,
            "ticket_id": self.ticket_id,
            "ticket_number": self.ticket_number,
            "missing_fields": self.missing_fields,
            "clarification_prompt": self.clarification_prompt,
            "handoff_summary": self.handoff_summary,
            "error": self.error,
        }
