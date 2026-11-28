"""Sentiment analysis module: multilingual classification, conversation history tracking, and policy-safe tone modulation."""

from src.modules.sentiment.classifier import MultilingualSentimentClassifier
from src.modules.sentiment.history import SentimentHistoryTracker
from src.modules.sentiment.models import (
    ConversationSentimentState,
    SentimentResult,
    SentimentType,
)
from src.modules.sentiment.tone_modulator import ToneModulator

__all__ = [
    "SentimentType",
    "SentimentResult",
    "ConversationSentimentState",
    "MultilingualSentimentClassifier",
    "SentimentHistoryTracker",
    "ToneModulator",
]
