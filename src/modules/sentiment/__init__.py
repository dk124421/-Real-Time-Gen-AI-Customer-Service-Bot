"""Sentiment and escalation intelligence module."""

from src.modules.sentiment.audit import EscalationAuditLogger
from src.modules.sentiment.classifier import MultilingualSentimentClassifier
from src.modules.sentiment.escalation import (
    EscalationDecision,
    EscalationEngine,
)
from src.modules.sentiment.high_risk import (
    HighRiskAssessment,
    HighRiskDetector,
    HighRiskType,
)
from src.modules.sentiment.history import SentimentHistoryTracker
from src.modules.sentiment.models import (
    ConversationSentimentState,
    SentimentResult,
    SentimentType,
)
from src.modules.sentiment.on_call import (
    DispatchDecision,
    OnCallDispatcher,
)
from src.modules.sentiment.tone_modulator import ToneModulator

__all__ = [
    "SentimentType",
    "SentimentResult",
    "ConversationSentimentState",
    "MultilingualSentimentClassifier",
    "SentimentHistoryTracker",
    "ToneModulator",
    "HighRiskType",
    "HighRiskAssessment",
    "HighRiskDetector",
    "EscalationDecision",
    "EscalationEngine",
    "DispatchDecision",
    "OnCallDispatcher",
    "EscalationAuditLogger",
]
