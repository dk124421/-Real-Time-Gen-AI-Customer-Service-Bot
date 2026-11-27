"""Duplicate ticket detection, related issue grouping, and issue separation manager."""

from dataclasses import dataclass
from typing import List, Optional, Set
import logging

from src.core.database import TicketRecord
from src.core.security import mask_sensitive_data
from src.modules.ticketing.models import ExtractedTicketData, IssueCategory

logger = logging.getLogger(__name__)


@dataclass
class DeduplicationResult:
    """Outcome of duplicate detection and relationship grouping."""
    is_duplicate: bool
    is_related: bool
    matched_ticket_id: Optional[str] = None
    matched_ticket_number: Optional[str] = None
    group_id: Optional[str] = None
    action: str = "CREATE_NEW"  # "DUPLICATE_MERGED", "GROUPED_AS_RELATED", "CREATE_SEPARATE", "CREATE_NEW"
    summary_note: str = ""
    masked_handoff_summary: str = ""


class TicketDeduplicationManager:
    """Detects duplicate requests, groups related issues on the same product, and isolates unrelated issues."""

    @classmethod
    def analyze_and_group(
        cls,
        new_ticket: ExtractedTicketData,
        existing_tickets: List[TicketRecord],
    ) -> DeduplicationResult:
        """Compare incoming ticket against open existing tickets for duplicate detection and clustering."""
        if not existing_tickets:
            return DeduplicationResult(
                is_duplicate=False,
                is_related=False,
                action="CREATE_NEW",
                summary_note="No existing open tickets found. New ticket authorized.",
            )

        # Normalize incoming customer identifiers
        new_email = (new_ticket.customer_email or "").strip().lower()
        new_phone = (new_ticket.customer_phone or "").strip()
        new_order = (new_ticket.order_id or "").strip().upper()
        new_prod = (new_ticket.product_name or "").strip().lower()
        new_cat = new_ticket.issue_category.value if isinstance(new_ticket.issue_category, IssueCategory) else str(new_ticket.issue_category)

        # Filter tickets belonging to the same customer
        customer_open_tickets: List[TicketRecord] = []
        for t in existing_tickets:
            if t.status in ["resolved", "closed"]:
                continue
            t_email = (t.customer_email or "").strip().lower()
            t_phone = (t.customer_phone or "").strip()

            email_match = bool(new_email and t_email and new_email == t_email)
            phone_match = bool(new_phone and t_phone and new_phone == t_phone)

            if email_match or phone_match:
                customer_open_tickets.append(t)

        if not customer_open_tickets:
            return DeduplicationResult(
                is_duplicate=False,
                is_related=False,
                action="CREATE_NEW",
                summary_note="No open tickets for this customer. New ticket authorized.",
            )

        # 1. Exact Duplicate Detection
        for existing in customer_open_tickets:
            ex_order = (existing.order_id or "").strip().upper()
            ex_summary = (existing.issue_summary or "").lower()

            # Condition A: Matching Order ID and matching category
            order_match = bool(new_order and ex_order and new_order == ex_order)
            text_similarity = cls._compute_keyword_overlap(new_ticket.issue_summary or "", ex_summary)

            if (order_match and text_similarity >= 0.4) or text_similarity >= 0.75:
                raw_summary = (
                    f"DUPLICATE DETECTED: Merged with existing Ticket {existing.ticket_number}. "
                    f"Customer: {new_ticket.customer_name or existing.customer_name or 'N/A'}, "
                    f"Email: {new_email or existing.customer_email or 'N/A'}, "
                    f"Phone: {new_phone or existing.customer_phone or 'N/A'}, "
                    f"Order: {new_order or ex_order or 'N/A'}. Reason: Identical request resubmitted."
                )
                return DeduplicationResult(
                    is_duplicate=True,
                    is_related=True,
                    matched_ticket_id=existing.id,
                    matched_ticket_number=existing.ticket_number,
                    group_id=existing.ticket_number,
                    action="DUPLICATE_MERGED",
                    summary_note=f"Exact duplicate of active ticket {existing.ticket_number}.",
                    masked_handoff_summary=mask_sensitive_data(raw_summary),
                )

        # 2. Related Issue Grouping (e.g. same product or same order with different specific sub-issue)
        for existing in customer_open_tickets:
            ex_prod = (existing.product_name or "").strip().lower()
            ex_order = (existing.order_id or "").strip().upper()

            prod_match = bool(new_prod and ex_prod and new_prod == ex_prod)
            order_match = bool(new_order and ex_order and new_order == ex_order)

            if prod_match or order_match:
                raw_summary = (
                    f"RELATED ISSUE GROUPED: Grouped under master Ticket {existing.ticket_number}. "
                    f"Product: {new_prod or ex_prod}. Sub-issue: {new_ticket.issue_summary}. "
                    f"Primary issue: {existing.issue_summary}."
                )
                return DeduplicationResult(
                    is_duplicate=False,
                    is_related=True,
                    matched_ticket_id=existing.id,
                    matched_ticket_number=existing.ticket_number,
                    group_id=existing.ticket_number,
                    action="GROUPED_AS_RELATED",
                    summary_note=f"Related to existing ticket {existing.ticket_number} under group {existing.ticket_number}.",
                    masked_handoff_summary=mask_sensitive_data(raw_summary),
                )

        # 3. Separate Unrelated Issues (Different product and different order)
        raw_summary = (
            f"SEPARATE TICKET: Customer has existing open tickets, but this issue pertains to a distinct "
            f"product/order ({new_prod or 'N/A'}, {new_order or 'N/A'}). Creating separate independent ticket."
        )
        return DeduplicationResult(
            is_duplicate=False,
            is_related=False,
            action="CREATE_SEPARATE",
            summary_note="Distinct issue separated from other open customer tickets.",
            masked_handoff_summary=mask_sensitive_data(raw_summary),
        )

    @staticmethod
    def _compute_keyword_overlap(text1: str, text2: str) -> float:
        """Compute Jaccard token overlap between two issue descriptions."""
        if not text1 or not text2:
            return 0.0

        def tokenize(s: str) -> Set[str]:
            words = set(s.lower().replace("-", " ").replace("_", " ").split())
            stopwords = {"i", "a", "the", "my", "is", "am", "to", "for", "in", "and", "have", "with", "please", "help"}
            return {w for w in words if w not in stopwords and len(w) > 2}

        set1 = tokenize(text1)
        set2 = tokenize(text2)

        if not set1 or not set2:
            return 0.0

        intersection = len(set1.intersection(set2))
        union = len(set1.union(set2))
        return round(intersection / union, 4) if union > 0 else 0.0
