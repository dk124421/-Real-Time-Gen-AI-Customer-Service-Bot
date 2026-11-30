"""Conversation intelligence module: multilingual processing, entity invariance, and session lifecycle."""

from src.modules.conversation.correction import CorrectionHandler
from src.modules.conversation.entity_invariance import EntityInvarianceProtector
from src.modules.conversation.models import (
    CorrectionResult,
    LanguageDetectionResult,
    MultiRequestItem,
    ProcessedMessage,
    SupportedLanguage,
)
from src.modules.conversation.multi_request import MultiRequestExtractor
from src.modules.conversation.multilingual import MultilingualConversationManager
from src.modules.conversation.normalizer import InputNormalizer

__all__ = [
    "SupportedLanguage",
    "LanguageDetectionResult",
    "MultiRequestItem",
    "CorrectionResult",
    "ProcessedMessage",
    "EntityInvarianceProtector",
    "InputNormalizer",
    "MultiRequestExtractor",
    "CorrectionHandler",
    "MultilingualConversationManager",
]
