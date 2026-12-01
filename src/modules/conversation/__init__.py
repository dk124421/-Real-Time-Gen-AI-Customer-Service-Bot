"""Conversation intelligence module: multilingual processing, entity invariance, context retention, and session lifecycle."""

from src.modules.conversation.context import ContextWindowManager
from src.modules.conversation.correction import CorrectionHandler
from src.modules.conversation.entity_invariance import EntityInvarianceProtector
from src.modules.conversation.models import (
    ContextMessage,
    CorrectionResult,
    LanguageDetectionResult,
    MultiRequestItem,
    ProcessedMessage,
    SessionContextState,
    SessionResumeResult,
    SupportedLanguage,
)
from src.modules.conversation.multi_request import MultiRequestExtractor
from src.modules.conversation.multilingual import MultilingualConversationManager
from src.modules.conversation.normalizer import InputNormalizer
from src.modules.conversation.session_manager import SessionManager

__all__ = [
    "SupportedLanguage",
    "LanguageDetectionResult",
    "MultiRequestItem",
    "CorrectionResult",
    "ProcessedMessage",
    "ContextMessage",
    "SessionContextState",
    "SessionResumeResult",
    "EntityInvarianceProtector",
    "InputNormalizer",
    "MultiRequestExtractor",
    "CorrectionHandler",
    "MultilingualConversationManager",
    "ContextWindowManager",
    "SessionManager",
]
