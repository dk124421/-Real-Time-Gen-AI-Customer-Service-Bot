"""Conversation history sentiment tracker: trajectory analysis, consecutive negative count, and recency weighting."""

from typing import List, Optional

from src.core.config import get_settings
from src.modules.sentiment.classifier import MultilingualSentimentClassifier
from src.modules.sentiment.models import (
    ConversationSentimentState,
    SentimentResult,
    SentimentType,
)


class SentimentHistoryTracker:
    """Tracks cumulative conversational sentiment trajectory and monitors repetitive negative distress."""

    NEGATIVE_CLASSES = {
        SentimentType.NEGATIVE,
        SentimentType.FRUSTRATED,
        SentimentType.SARCASTIC,
    }

    def __init__(self, max_consecutive_negative: Optional[int] = None):
        settings = get_settings()
        self.max_consecutive_negative = (
            max_consecutive_negative
            if max_consecutive_negative is not None
            else settings.max_consecutive_negative_messages
        )
        self.history: List[SentimentResult] = []

    def add_message(self, text: str) -> SentimentResult:
        """Analyze a new incoming user message and record into session history."""
        result = MultilingualSentimentClassifier.classify(text)
        self.history.append(result)
        return result

    def get_state(self) -> ConversationSentimentState:
        """Compute the current trajectory, consecutive negative count, and recency-weighted sentiment."""
        if not self.history:
            return ConversationSentimentState(
                current_sentiment=SentimentType.NEUTRAL,
                overall_sentiment=SentimentType.NEUTRAL,
                trajectory=[],
                consecutive_negative_count=0,
                average_confidence=1.0,
                requires_deescalation=False,
                turn_count=0,
            )

        trajectory = [item.sentiment for item in self.history]
        current_sentiment = trajectory[-1]

        # 1. Calculate consecutive negative messages backwards from latest turn
        consecutive_negatives = 0
        for sent in reversed(trajectory):
            if sent in self.NEGATIVE_CLASSES:
                consecutive_negatives += 1
            else:
                break

        requires_deescalation = consecutive_negatives >= self.max_consecutive_negative

        # 2. Recency-weighted overall sentiment calculation
        # Weights: 1.0, 1.4, 1.96 ... (recent messages weighted more heavily)
        class_weights = {s: 0.0 for s in SentimentType}
        total_conf = 0.0

        num_turns = len(self.history)
        for i, item in enumerate(self.history):
            recency_weight = 1.3 ** (i)
            class_weights[item.sentiment] += recency_weight * item.confidence
            total_conf += item.confidence

        avg_conf = round(total_conf / num_turns, 4)
        overall_sentiment = max(class_weights, key=class_weights.get)

        return ConversationSentimentState(
            current_sentiment=current_sentiment,
            overall_sentiment=overall_sentiment,
            trajectory=trajectory,
            consecutive_negative_count=consecutive_negatives,
            average_confidence=avg_conf,
            requires_deescalation=requires_deescalation,
            turn_count=num_turns,
        )

    def reset(self):
        """Reset conversation sentiment history."""
        self.history.clear()
