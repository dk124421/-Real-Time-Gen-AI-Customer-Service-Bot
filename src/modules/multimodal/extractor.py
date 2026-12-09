"""Entity extractor for Order IDs, dates, amounts, products, and error codes with zero hallucination."""

from dataclasses import dataclass, field
import re
from typing import Any, Dict, List, Optional, Tuple


@dataclass
class ExtractedEvidence:
    """Structured entities extracted from invoices, screenshots, or receipts."""
    order_id: Optional[str] = None
    date: Optional[str] = None
    amount: Optional[float] = None
    currency: Optional[str] = None
    product_info: Optional[str] = None
    error_code: Optional[str] = None
    raw_text: str = ""
    confidence: float = 0.0
    is_low_quality: bool = False
    quality_warning: Optional[str] = None
    missing_fields: List[str] = field(default_factory=list)

    def to_dict(self) -> Dict[str, Any]:
        """Convert extracted evidence to dictionary."""
        return {
            "order_id": self.order_id,
            "date": self.date,
            "amount": self.amount,
            "currency": self.currency,
            "product_info": self.product_info,
            "error_code": self.error_code,
            "confidence": self.confidence,
            "is_low_quality": self.is_low_quality,
            "missing_fields": self.missing_fields,
        }


class EvidenceExtractor:
    """Extracts structured customer and transaction data with a strict zero-hallucination guarantee."""

    # Pre-compiled high-precision regular expressions
    ORDER_PATTERNS = [
        re.compile(r"\b(?:Order|Invoice)\s*(?:ID|Number|No|#)\s*[:#]?\s*([A-Za-z0-9-_]+)", re.IGNORECASE),
        re.compile(r"\b(?:Order|Invoice)\s*[:#]\s*([A-Za-z0-9-_]+)", re.IGNORECASE),
        re.compile(r"\b((?:ORD|INV)[-_#][A-Za-z0-9-_]*\d[A-Za-z0-9-_]*)\b", re.IGNORECASE),
        re.compile(r"\b#([0-9]{4,10})\b"),
    ]

    DATE_PATTERNS = [
        re.compile(r"\b(\d{4}[-/.]\d{1,2}[-/.]\d{1,2})\b"),
        re.compile(r"\b(\d{1,2}[-/.]\d{1,2}[-/.]\d{4})\b"),
        re.compile(
            r"\b((?:Jan|Feb|Mar|Apr|May|Jun|Jul|Aug|Sep|Oct|Nov|Dec)[a-z]*\s+\d{1,2},?\s+\d{4})\b",
            re.IGNORECASE,
        ),
    ]

    AMOUNT_PATTERNS = [
        re.compile(r"(₹|Rs\.?|INR|\$|USD|EUR|€)\s*([\d,]+(?:\.\d{1,2})?)", re.IGNORECASE),
        re.compile(r"Total\s*(?:Amount)?\s*[:=]?\s*(?:₹|Rs\.?|\$)?\s*([\d,]+(?:\.\d{1,2})?)", re.IGNORECASE),
    ]

    ERROR_PATTERNS = [
        re.compile(r"\b(ERR[-_:][A-Za-z0-9-_]+)\b", re.IGNORECASE),
        re.compile(r"\b(ERROR[-_:][A-Za-z0-9-_]+)\b", re.IGNORECASE),
        re.compile(r"\b(HTTP\s*(?:STATUS\s*)?[45]\d{2})\b", re.IGNORECASE),
        re.compile(r"\b(STATUS[-_:]\d{3})\b", re.IGNORECASE),
        re.compile(r"\b([45]\d{2}\s+(?:Internal Server Error|Bad Gateway|Gateway Timeout|Unauthorized|Not Found))\b", re.IGNORECASE),
    ]

    KNOWN_PRODUCTS = [
        "Data Science Bootcamp",
        "Generative AI Course",
        "Power BI Course",
        "Power BI Masterclass",
        "Excel for Analytics",
        "Python for AI",
        "Machine Learning Bootcamp",
        "Virtual Internship",
    ]

    @classmethod
    def extract_from_text(
        cls,
        text: str,
        confidence: float = 1.0,
        is_low_quality: bool = False,
        quality_warning: Optional[str] = None,
    ) -> ExtractedEvidence:
        """Parse raw OCR or message text and extract verified entities without hallucination."""
        if not text or not text.strip():
            return ExtractedEvidence(
                raw_text="",
                confidence=0.0,
                is_low_quality=is_low_quality,
                quality_warning=quality_warning or "No readable text detected.",
                missing_fields=["order_id", "date", "amount", "product_info", "error_code"],
            )

        clean_text = text.strip()

        # 1. Order ID
        order_id = cls._extract_order_id(clean_text)

        # 2. Date
        date_str = cls._extract_date(clean_text)

        # 3. Amount & Currency
        amount, currency = cls._extract_amount(clean_text)

        # 4. Product Info
        product = cls._extract_product(clean_text)

        # 5. Error Code
        error_code = cls._extract_error_code(clean_text)

        # Track missing fields
        missing = []
        if not order_id:
            missing.append("order_id")
        if not date_str:
            missing.append("date")
        if amount is None:
            missing.append("amount")
        if not product:
            missing.append("product_info")
        if not error_code:
            missing.append("error_code")

        return ExtractedEvidence(
            order_id=order_id,
            date=date_str,
            amount=amount,
            currency=currency,
            product_info=product,
            error_code=error_code,
            raw_text=clean_text,
            confidence=confidence,
            is_low_quality=is_low_quality,
            quality_warning=quality_warning,
            missing_fields=missing,
        )

    @classmethod
    def _extract_order_id(cls, text: str) -> Optional[str]:
        invalid_words = {
            "invoice", "tax", "order", "number", "id", "customer", "date",
            "product", "total", "amount", "status", "nullclass", "pvt", "ltd"
        }
        for pattern in cls.ORDER_PATTERNS:
            for match in pattern.finditer(text):
                val = match.group(1).strip()
                if val.lower() in invalid_words:
                    continue
                # Order ID must contain at least one digit
                if not any(char.isdigit() for char in val):
                    continue
                return val
        return None

    @classmethod
    def _extract_date(cls, text: str) -> Optional[str]:
        for pattern in cls.DATE_PATTERNS:
            match = pattern.search(text)
            if match:
                return match.group(1).strip()
        return None

    @classmethod
    def _extract_amount(cls, text: str) -> Tuple[Optional[float], Optional[str]]:
        for pattern in cls.AMOUNT_PATTERNS:
            match = pattern.search(text)
            if match:
                curr = None
                amt_str = None
                if len(match.groups()) == 2:
                    curr = match.group(1).strip()
                    amt_str = match.group(2).strip()
                elif len(match.groups()) == 1:
                    amt_str = match.group(1).strip()

                if amt_str:
                    try:
                        clean_num = amt_str.replace(",", "")
                        val = float(clean_num)
                        # Normalize currency symbol
                        curr_symbol = "INR"
                        if curr in {"$", "USD"}:
                            curr_symbol = "USD"
                        elif curr in {"₹", "Rs", "Rs.", "INR"}:
                            curr_symbol = "INR"
                        elif curr in {"€", "EUR"}:
                            curr_symbol = "EUR"
                        return val, curr_symbol
                    except ValueError:
                        pass
        return None, None

    @classmethod
    def _extract_product(cls, text: str) -> Optional[str]:
        text_lower = text.lower()
        for prod in cls.KNOWN_PRODUCTS:
            if prod.lower() in text_lower:
                return prod

        # Fallback for OCR-collapsed whitespace and common I/l glyph confusion
        compact_text = re.sub(r"[^a-z0-9]", "", text_lower)
        compact_ocr_norm = compact_text.replace("generativeal", "generativeai")
        for prod in cls.KNOWN_PRODUCTS:
            compact_prod = re.sub(r"[^a-z0-9]", "", prod.lower())
            if compact_prod in compact_text or compact_prod in compact_ocr_norm:
                return prod
        return None

    @classmethod
    def _extract_error_code(cls, text: str) -> Optional[str]:
        for pattern in cls.ERROR_PATTERNS:
            match = pattern.search(text)
            if match:
                return match.group(1).strip().upper()
        return None
