"""Data models for multilingual processing, code-switching, entity invariance, and multi-requests."""

from dataclasses import dataclass, field
from enum import Enum
from typing import Any, Dict, List, Optional


class SupportedLanguage(str, Enum):
    """The four core supported application languages."""
    ENGLISH = "en"
    SPANISH = "es"
    FRENCH = "fr"
    HINDI = "hi"


@dataclass
class LanguageDetectionResult:
    """Language detection outcome with confidence and code-switching indicators."""
    primary_language: str
    confidence: float
    is_code_switched: bool = False
    detected_languages: List[str] = field(default_factory=list)
    language_distribution: Dict[str, float] = field(default_factory=dict)
    is_low_confidence: bool = False


@dataclass
class MultiRequestItem:
    """An individual sub-request extracted from a multi-intent message."""
    index: int
    raw_subtext: str
    intent_category: str
    order_id: Optional[str] = None
    product_name: Optional[str] = None
    action_required: str = ""


@dataclass
class CorrectionResult:
    """Details of a customer correction of previously supplied information."""
    has_correction: bool
    field_corrected: Optional[str] = None
    old_value: Optional[str] = None
    new_value: Optional[str] = None
    raw_correction_clause: Optional[str] = None


@dataclass
class ProcessedMessage:
    """Fully processed customer message incorporating entity preservation, normalization, and intent analysis."""
    original_text: str
    normalized_text: str
    language: str
    language_confidence: float
    is_code_switched: bool
    is_low_confidence: bool
    clarification_prompt: Optional[str] = None
    preserved_entities: Dict[str, str] = field(default_factory=dict)
    sub_requests: List[MultiRequestItem] = field(default_factory=list)
    correction: Optional[CorrectionResult] = None
    intent_confidence: float = 1.0

    def to_dict(self) -> Dict[str, Any]:
        """Convert processed message to dictionary."""
        return {
            "original_text": self.original_text,
            "normalized_text": self.normalized_text,
            "language": self.language,
            "language_confidence": round(self.language_confidence, 4),
            "is_code_switched": self.is_code_switched,
            "is_low_confidence": self.is_low_confidence,
            "clarification_prompt": self.clarification_prompt,
            "preserved_entities": self.preserved_entities,
            "sub_requests_count": len(self.sub_requests),
            "has_correction": self.correction.has_correction if self.correction else False,
            "intent_confidence": round(self.intent_confidence, 4),
        }
