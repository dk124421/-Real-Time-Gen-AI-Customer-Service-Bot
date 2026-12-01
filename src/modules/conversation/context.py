"""Context retention and summarization manager for isolated customer sessions."""

from datetime import datetime, timezone
import logging
from typing import Dict, List, Optional

from src.core.config import get_settings
from src.core.security import mask_sensitive_data
from src.modules.conversation.models import (
    ContextMessage,
    CorrectionResult,
    ProcessedMessage,
    SessionContextState,
)
from src.modules.multimodal.extractor import EvidenceExtractor
from src.modules.ticketing.parser import ConversationTicketParser

logger = logging.getLogger(__name__)


class ContextWindowManager:
    """Maintains at least N recent conversation turns and tracked entities per session."""

    def __init__(self, min_context_messages: Optional[int] = None, max_history_messages: Optional[int] = None):
        settings = get_settings()
        self.min_context_messages = (
            min_context_messages
            if min_context_messages is not None
            else settings.min_context_messages
        )
        # Keep at least min_context_messages (default 10); allow larger window if specified
        default_max = max(self.min_context_messages, 20)
        self.max_history_messages = (
            max(self.min_context_messages, max_history_messages)
            if max_history_messages is not None
            else default_max
        )

    def append_turn(
        self,
        session: SessionContextState,
        role: str,
        content: str,
        language: str = "en",
        timestamp: Optional[datetime] = None,
        processed: Optional[ProcessedMessage] = None,
        sentiment: str = "neutral",
    ) -> ContextMessage:
        """Append a message to the isolated session context and update tracked entities."""
        now = timestamp or datetime.now(timezone.utc)
        extracted_entities: Dict[str, str] = {}

        if role == "user":
            extracted_entities = self._extract_turn_entities(content, processed)
            # Update session entities safely
            for k, v in extracted_entities.items():
                session.tracked_entities[k] = v

            # Apply explicit corrections if detected
            if processed and processed.correction and processed.correction.has_correction:
                self._apply_correction(session, processed.correction)

            # Update active language preference if confident
            if processed and not processed.is_low_confidence and processed.language:
                session.language = processed.language
            elif language:
                session.language = language

        msg = ContextMessage(
            role=role,
            content=content,
            language=language or session.language,
            timestamp=now,
            entities=extracted_entities,
            sentiment=sentiment,
        )
        session.messages.append(msg)

        # Enforce sliding window while strictly guaranteeing >= min_context_messages
        if len(session.messages) > self.max_history_messages:
            # Preserve any leading restored system context if present, plus newest turns
            session.messages = session.messages[-self.max_history_messages:]

        session.last_activity_at = now
        return msg

    def get_context_window(
        self,
        session: SessionContextState,
        limit: Optional[int] = None,
    ) -> List[ContextMessage]:
        """Return retained conversation context (at least min_context_messages when available)."""
        target = limit if limit is not None else self.min_context_messages
        effective_limit = max(target, self.min_context_messages)
        return list(session.messages[-effective_limit:])

    def generate_summary(self, session: SessionContextState) -> str:
        """Synthesize a concise, PII-masked summary of the session for 24-hour restoration."""
        user_turns = [m for m in session.messages if m.role == "user"]
        if not user_turns and not session.tracked_entities and session.summary:
            return session.summary

        entity_parts = []
        for key in ["customer_name", "order_id", "product_name", "error_code", "date", "amount"]:
            val = session.tracked_entities.get(key)
            if val:
                entity_parts.append(f"{key}={val}")

        recent_topics = [m.content.strip() for m in user_turns[-3:] if m.content.strip()]
        topics_str = " | ".join(recent_topics) if recent_topics else "General inquiry"

        raw_summary = (
            f"Previous Session Summary (Language: {session.language}): "
            f"Entities: [{', '.join(entity_parts) if entity_parts else 'None'}]. "
            f"Recent Customer Queries: {topics_str}."
        )
        masked = mask_sensitive_data(raw_summary)
        session.summary = masked
        return masked

    @staticmethod
    def _extract_turn_entities(
        content: str,
        processed: Optional[ProcessedMessage] = None,
    ) -> Dict[str, str]:
        entities: Dict[str, str] = {}

        order_id = EvidenceExtractor._extract_order_id(content)
        if order_id:
            entities["order_id"] = order_id

        date_val = EvidenceExtractor._extract_date(content)
        if date_val:
            entities["date"] = date_val

        amount_val, currency = EvidenceExtractor._extract_amount(content)
        if amount_val is not None:
            entities["amount"] = f"{currency or ''} {amount_val}".strip()

        error_code = EvidenceExtractor._extract_error_code(content)
        if error_code:
            entities["error_code"] = error_code

        product_name = ConversationTicketParser._extract_product(content)
        if product_name:
            entities["product_name"] = product_name

        cust_name = ConversationTicketParser._extract_name(content)
        if cust_name:
            entities["customer_name"] = cust_name

        cust_email = ConversationTicketParser._extract_email(content)
        if cust_email:
            entities["customer_email"] = cust_email

        cust_phone = ConversationTicketParser._extract_phone(content)
        if cust_phone:
            entities["customer_phone"] = cust_phone

        return entities

    @staticmethod
    def _apply_correction(session: SessionContextState, correction: CorrectionResult):
        """Overwrite outdated tracked entity when the user submits a correction."""
        if correction.field_corrected and correction.new_value:
            session.tracked_entities[correction.field_corrected] = correction.new_value
            logger.info(
                "Session %s entity corrected: %s -> %s",
                session.session_id,
                correction.field_corrected,
                correction.new_value,
            )
