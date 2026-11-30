"""Multi-request parser: identifies and splits multiple inquiries in a single customer message."""

import re
from typing import List

from src.modules.conversation.models import MultiRequestItem
from src.modules.multimodal.extractor import EvidenceExtractor
from src.modules.ticketing.parser import ConversationTicketParser


class MultiRequestExtractor:
    """Disaggregates composite multi-intent customer messages into structured individual requests."""

    SPLIT_PATTERNS = [
        re.compile(r"\b(?:and\s+also|as\s+well\s+as|in\s+addition|additionally|plus)\b", re.IGNORECASE),
        re.compile(r"\b(?:y\s+adem[aá]s|adem[aá]s|tambi[eé]n)\b", re.IGNORECASE),
        re.compile(r"\b(?:et\s+aussi|de\s+plus|ainsi\s+que|par\s+ailleurs)\b", re.IGNORECASE),
        re.compile(r"\b(?:aur\s+saath\s+hi|aur\s+bhi|saath\s+mein)\b", re.IGNORECASE),
        re.compile(r"[;]\s*|\n{2,}"),
    ]

    @classmethod
    def extract_requests(cls, text: str) -> List[MultiRequestItem]:
        """Split text into individual requests if multiple intents are present."""
        if not text or not text.strip():
            return []

        clean_text = text.strip()

        # Check if text contains multiple splitting boundaries
        segments = [clean_text]
        for pattern in cls.SPLIT_PATTERNS:
            new_segments = []
            for seg in segments:
                parts = pattern.split(seg)
                for p in parts:
                    clean_p = p.strip()
                    if len(clean_p) > 5:
                        new_segments.append(clean_p)
            segments = new_segments

        # If no split was made, check for strong sentence-level boundary with different intents
        if len(segments) <= 1:
            sentence_parts = [s.strip() for s in re.split(r"[.?!]\s+", clean_text) if len(s.strip()) > 8]
            if len(sentence_parts) >= 2:
                # Only split sentences if they contain distinct intents or products
                cat1 = ConversationTicketParser._classify_issue(sentence_parts[0])
                cat2 = ConversationTicketParser._classify_issue(sentence_parts[1])
                if cat1 != cat2:
                    segments = sentence_parts

        items: List[MultiRequestItem] = []
        for idx, segment in enumerate(segments):
            order_id = EvidenceExtractor._extract_order_id(segment)
            product = ConversationTicketParser._extract_product(segment)
            cat = ConversationTicketParser._classify_issue(segment)

            items.append(
                MultiRequestItem(
                    index=idx + 1,
                    raw_subtext=segment,
                    intent_category=cat.value,
                    order_id=order_id,
                    product_name=product,
                    action_required=f"Handle {cat.value} inquiry.",
                )
            )

        return items
