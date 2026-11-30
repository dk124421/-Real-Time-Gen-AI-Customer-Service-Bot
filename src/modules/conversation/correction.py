"""Customer correction handler: parses and updates revised order IDs, emails, and product claims."""

import re
from typing import Optional

from src.modules.conversation.models import CorrectionResult
from src.modules.multimodal.extractor import EvidenceExtractor
from src.modules.ticketing.parser import ConversationTicketParser


class CorrectionHandler:
    """Detects and extracts user revisions and corrected details."""

    CORRECTION_INDICATORS = [
        re.compile(r"\b(?:actually|correction|wait|in\s+fact|sorry|my\s+bad)\b", re.IGNORECASE),
        re.compile(r"\b(?:en\s+realidad|perd[oó]n|correcci[oó]n|en\s+verdad)\b", re.IGNORECASE),
        re.compile(r"\b(?:en\s+fait|pardon|correction|je\s+me\s+suis\s+tromp[eé])\b", re.IGNORECASE),
        re.compile(r"\b(?:galti\s+se|mera\s+matlab|are\s+nahi|correction)\b", re.IGNORECASE),
    ]

    NOT_PATTERN = re.compile(
        r"(?:is|it's|it\s+is|son|es)\s+([A-Za-z0-9-_@.]+)\s*(?:,|;)?\s*(?:not|instead\s+of|y\s+no|pas|nahi)\s+([A-Za-z0-9-_@.]+)",
        re.IGNORECASE,
    )

    @classmethod
    def detect_correction(cls, text: str) -> CorrectionResult:
        """Analyze text to determine if the customer is revising previously provided information."""
        if not text or not text.strip():
            return CorrectionResult(has_correction=False)

        clean_text = text.strip()
        has_indicator = any(pat.search(clean_text) for pat in cls.CORRECTION_INDICATORS)
        not_match = cls.NOT_PATTERN.search(clean_text)

        if not has_indicator and not not_match:
            return CorrectionResult(has_correction=False)

        # 1. Check direct "X, not Y" format
        if not_match:
            new_val = not_match.group(1).strip().strip(".,;:?!")
            old_val = not_match.group(2).strip().strip(".,;:?!")
            field_name = cls._infer_field_type(new_val)
            return CorrectionResult(
                has_correction=True,
                field_corrected=field_name,
                old_value=old_val,
                new_value=new_val,
                raw_correction_clause=not_match.group(0),
            )

        # 2. Check explicitly stated corrected entity with indicator
        # E.g., "Actually, my order is ORD-99182" or "Correction: email is jane@example.com"
        extracted_order = EvidenceExtractor._extract_order_id(clean_text)
        extracted_email = ConversationTicketParser._extract_email(clean_text)
        extracted_prod = ConversationTicketParser._extract_product(clean_text)

        if extracted_order:
            return CorrectionResult(
                has_correction=True,
                field_corrected="order_id",
                new_value=extracted_order,
                raw_correction_clause=clean_text,
            )
        elif extracted_email:
            return CorrectionResult(
                has_correction=True,
                field_corrected="customer_email",
                new_value=extracted_email,
                raw_correction_clause=clean_text,
            )
        elif extracted_prod:
            return CorrectionResult(
                has_correction=True,
                field_corrected="product_name",
                new_value=extracted_prod,
                raw_correction_clause=clean_text,
            )

        return CorrectionResult(
            has_correction=True,
            field_corrected="general",
            raw_correction_clause=clean_text,
        )

    @classmethod
    def _infer_field_type(cls, value: str) -> str:
        if "@" in value:
            return "customer_email"
        if any(c.isdigit() for c in value) and ("ord" in value.lower() or "inv" in value.lower() or len(value) >= 4):
            return "order_id"
        for prod in ConversationTicketParser.PRODUCT_CATALOG:
            if prod.lower() in value.lower():
                return "product_name"
        return "general"
