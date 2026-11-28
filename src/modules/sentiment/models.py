"""Sentiment models and data structures supporting 6 emotion classes across multiple languages."""

from dataclasses import dataclass, field
from enum import Enum
from typing import Dict, List, Optional


class SentimentType(str, Enum):
    """Six emotion and sentiment classes required by customer service intelligence."""
    POSITIVE = "positive"
    NEUTRAL = "neutral"
    NEGATIVE = "negative"
    FRUSTRATED = "frustrated"
    URGENT = "urgent"
    SARCASTIC = "sarcastic"


@dataclass
class SentimentResult:
    """Individual message sentiment analysis result with calibrated confidence."""
    sentiment: SentimentType
    confidence: float
    scores: Dict[str, float] = field(default_factory=dict)
    detected_language: str = "en"
    is_sarcastic: bool = False
    intensity: float = 1.0
    detected_markers: List[str] = field(default_factory=list)

    def to_dict(self):
        """Convert sentiment result to dictionary."""
        return {
            "sentiment": self.sentiment.value,
            "confidence": round(self.confidence, 4),
            "scores": {k: round(v, 4) for k, v in self.scores.items()},
            "detected_language": self.detected_language,
            "is_sarcastic": self.is_sarcastic,
            "intensity": round(self.intensity, 4),
            "detected_markers": self.detected_markers,
        }


@dataclass
class ConversationSentimentState:
    """Aggregate conversational sentiment state across multiple turns."""
    current_sentiment: SentimentType
    overall_sentiment: SentimentType
    trajectory: List[SentimentType] = field(default_factory=list)
    consecutive_negative_count: int = 0
    average_confidence: float = 1.0
    requires_deescalation: bool = False
    turn_count: int = 0

    def to_dict(self):
        """Convert conversation sentiment state to dictionary."""
        return {
            "current_sentiment": self.current_sentiment.value,
            "overall_sentiment": self.overall_sentiment.value,
            "trajectory": [s.value for s in self.trajectory],
            "consecutive_negative_count": self.consecutive_negative_count,
            "average_confidence": round(self.average_confidence, 4),
            "requires_deescalation": self.requires_deescalation,
            "turn_count": self.turn_count,
        }
