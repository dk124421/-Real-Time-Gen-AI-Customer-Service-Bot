"""Entity invariance engine: protects order IDs, customer names, dates, amounts, and product titles from translation/corruption."""

import re
from typing import Dict, List, Tuple

from src.modules.multimodal.extractor import EvidenceExtractor


class EntityInvarianceProtector:
    """Safeguards critical business and customer entities from translation, spelling correction, or transliteration drift."""

    PRODUCT_CATALOG = [
        "Data Science Bootcamp",
        "Generative AI Course",
        "Power BI Masterclass",
        "Power BI Course",
        "Excel for Analytics",
        "Python for AI",
        "Machine Learning Bootcamp",
        "Virtual Internship",
        "Full Stack Web Development",
    ]

    DATE_PATTERNS = EvidenceExtractor.DATE_PATTERNS
    ORDER_PATTERNS = EvidenceExtractor.ORDER_PATTERNS
    AMOUNT_PATTERNS = [
        re.compile(r"(?:₹|Rs\.?|INR|\$|USD|EUR|€)\s*[\d,]+(?:\.\d{1,2})?", re.IGNORECASE),
        re.compile(r"\b[\d,]+(?:\.\d{1,2})?\s*(?:₹|Rs\.?|INR|\$|USD|EUR|€)\b", re.IGNORECASE),
    ]
    EMAIL_PATTERN = re.compile(r"\b[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,7}\b")
    NAME_PATTERNS = [
        re.compile(r"(?:[Mm]y\s+[Nn]ame\s+is|[Ii]\s+am|[Tt]his\s+is)\s+([A-Z][a-zA-Z]+(?:\s+[A-Z][a-zA-Z]+)+)"),
        re.compile(r"(?:[Cc]ustomer(?:\s*[Nn]ame)?|[Nn]ame)\s*[:=]\s*([A-Z][a-zA-Z]+(?:\s+[A-Z][a-zA-Z]+)+)"),
    ]
    PHONE_PATTERNS = [
        re.compile(r"(?:\+91[-\s]?)?[6-9]\d{9}\b"),
        re.compile(r"(?:\+1[-\s]?)?\(?\d{3}\)?[-.\s]?\d{3}[-.\s]?\d{4}\b"),
    ]

    @classmethod
    def protect_entities(cls, text: str) -> Tuple[str, Dict[str, str]]:
        """Identify and replace all critical entities with immutable tokens."""
        if not text:
            return "", {}

        placeholders: Dict[str, str] = {}
        protected_text = text
        token_counter = 0

        # Helper to assign token
        def replace_with_token(match_str: str) -> str:
            nonlocal token_counter
            token = f"__ENTITY_LITERAL_{token_counter}__"
            placeholders[token] = match_str
            token_counter += 1
            return token

        # 1. Protect Emails
        for match in cls.EMAIL_PATTERN.finditer(protected_text):
            val = match.group(0)
            token = replace_with_token(val)
            protected_text = protected_text.replace(val, token, 1)

        # 1b. Protect Customer Names
        for pat in cls.NAME_PATTERNS:
            for match in list(pat.finditer(protected_text)):
                val = match.group(1).strip()
                if "__ENTITY_" not in val and len(val.split()) >= 2:
                    token = replace_with_token(val)
                    protected_text = protected_text.replace(val, token, 1)

        # 2. Protect Products (Sort by descending length to match longest titles first)
        for prod in sorted(cls.PRODUCT_CATALOG, key=len, reverse=True):
            pattern = re.compile(re.escape(prod), re.IGNORECASE)
            matches = list(pattern.finditer(protected_text))
            for m in matches:
                val = m.group(0)
                # Ensure we only replace if not already part of a token
                if "__ENTITY_" not in val:
                    token = replace_with_token(val)
                    protected_text = protected_text.replace(val, token, 1)

        # 3. Protect Order IDs / Invoices
        for pat in cls.ORDER_PATTERNS:
            matches = list(pat.finditer(protected_text))
            for m in matches:
                val = m.group(1).strip() if m.groups() else m.group(0).strip()
                # Must contain digits to avoid stopword collisions
                if any(c.isdigit() for c in val) and "__ENTITY_" not in val:
                    token = replace_with_token(val)
                    protected_text = protected_text.replace(val, token, 1)

        # 4. Protect Amounts
        for pat in cls.AMOUNT_PATTERNS:
            matches = list(pat.finditer(protected_text))
            for m in matches:
                val = m.group(0).strip()
                if "__ENTITY_" not in val:
                    token = replace_with_token(val)
                    protected_text = protected_text.replace(val, token, 1)

        # 5. Protect Dates
        for pat in cls.DATE_PATTERNS:
            matches = list(pat.finditer(protected_text))
            for m in matches:
                val = m.group(1).strip() if m.groups() else m.group(0).strip()
                if "__ENTITY_" not in val:
                    token = replace_with_token(val)
                    protected_text = protected_text.replace(val, token, 1)

        # 6. Protect Phone Numbers
        for pat in cls.PHONE_PATTERNS:
            matches = list(pat.finditer(protected_text))
            for m in matches:
                val = m.group(0).strip()
                if "__ENTITY_" not in val:
                    token = replace_with_token(val)
                    protected_text = protected_text.replace(val, token, 1)

        return protected_text, placeholders

    @classmethod
    def restore_entities(cls, text: str, placeholders: Dict[str, str]) -> str:
        """Replace immutable tokens back with their exact original literals."""
        if not text or not placeholders:
            return text

        restored_text = text
        for token, original_val in placeholders.items():
            restored_text = restored_text.replace(token, original_val)

        return restored_text
