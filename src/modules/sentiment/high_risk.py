"""High-risk complaint detector: account compromise, duplicate payment, and legal threats."""

from dataclasses import dataclass
from enum import Enum
import re
from typing import List, Optional, Tuple

from src.core.security import mask_sensitive_data
from src.modules.sentiment.classifier import MultilingualSentimentClassifier
from src.modules.sentiment.models import SentimentType


class HighRiskType(str, Enum):
    """High-risk threat and exposure classifications."""
    ACCOUNT_COMPROMISE = "account_compromise"
    DUPLICATE_PAYMENT = "duplicate_payment"
    LEGAL_THREAT = "legal_threat"
    DATA_BREACH = "data_breach"


@dataclass
class HighRiskAssessment:
    """Outcome of high-risk threat evaluation."""
    is_high_risk: bool
    risk_type: Optional[HighRiskType] = None
    matched_phrase: Optional[str] = None
    severity: str = "normal"  # "critical", "high", "normal"
    is_calm_complaint: bool = False
    sentiment_detected: SentimentType = SentimentType.NEUTRAL
    masked_summary: str = ""

    def to_dict(self):
        """Convert high risk assessment to dictionary."""
        return {
            "is_high_risk": self.is_high_risk,
            "risk_type": self.risk_type.value if self.risk_type else None,
            "matched_phrase": self.matched_phrase,
            "severity": self.severity,
            "is_calm_complaint": self.is_calm_complaint,
            "sentiment_detected": self.sentiment_detected.value,
            "masked_summary": self.masked_summary,
        }


class HighRiskDetector:
    """Evaluates customer messages for critical exposure risks, regardless of emotional tone (including calm complaints)."""

    # High-Risk Regular Expressions across EN, ES, FR, HI
    RISK_PATTERNS = {
        HighRiskType.ACCOUNT_COMPROMISE: [
            re.compile(r"\b(unauthorized\s+(?:access|login|activity|transaction|debit|user|charges?)|account\s+(?:was\s+|is\s+|has\s+been\s+)?hacked|compromised|stolen\s+credentials|unknown\s+login)\b", re.IGNORECASE),
            re.compile(r"\b(someone\s+(?:unauthorized\s+)?logged\s+into\s+my\s+account|(?:changed\s+my\s+password|password\s+changed)|otp\s+stolen|credential\s+leak)\b", re.IGNORECASE),
            re.compile(r"\b(cuenta\s+(?:fue\s+)?(hackeada|comprometida)|acceso\s+no\s+autorizado|inicio\s+de\s+sesi[oó]n\s+desconocido)\b", re.IGNORECASE),
            re.compile(r"\b(compte\s+(?:a\s+[eé]t[eé]\s+)?pirat[eé]|acc[eè]s\s+non\s+autoris[eé]|connexion\s+suspecte|identifiants\s+vol[eé]s)\b", re.IGNORECASE),
            re.compile(r"\b(account\s+hack|kisi\s+aur\s+ne\s+login\s+kiya|otp\s+chori|password\s+badal\s+diya|anjaan\s+login)\b", re.IGNORECASE),
        ],
        HighRiskType.DUPLICATE_PAYMENT: [
            re.compile(r"\b(charged\s+twice|double\s+payment|duplicate\s+payment|charged\s+multiple\s+times|deducted\s+twice)\b", re.IGNORECASE),
            re.compile(r"\b(unauthorized\s+debit|wrongly\s+debited|charged\s+again|double\s+billing)\b", re.IGNORECASE),
            re.compile(r"\b(cobrado\s+dos\s+veces|pago\s+duplicado|doble\s+cargo|d[eé]bito\s+no\s+autorizado)\b", re.IGNORECASE),
            re.compile(r"\b(d[eé]bit[eé]\s+deux\s+fois|paiement\s+en\s+double|double\s+facturation|factur[eé]\s+deux\s+fois)\b", re.IGNORECASE),
            re.compile(r"\b(do\s+baar\s+(?:paise|payment)\s+kat|(?:paise|payment)\s+do\s+baar(?:\s+kat)?|double\s+charge|extra\s+debit)\b", re.IGNORECASE),
        ],
        HighRiskType.LEGAL_THREAT: [
            re.compile(r"\b(lawyer|legal\s+action|sue\s+you|lawsuit|consumer\s+court|consumer\s+forum)\b", re.IGNORECASE),
            re.compile(r"\b(police\s+complaint|file\s+an\s+fir|legal\s+notice|regulatory\s+complaint|consumer\s+redressal)\b", re.IGNORECASE),
            re.compile(r"\b(abogado|demanda\s+judicial|demandar|tribunal\s+del\s+consumidor|acciones\s+legales)\b", re.IGNORECASE),
            re.compile(r"\b(avocat|poursuite\s+judiciaire|porter\s+plainte|tribunal\s+de\s+commerce|justice)\b", re.IGNORECASE),
            re.compile(r"\b(vakeel|vakil|kanuni\s+karwayi|court\s+notice|police\s+case|consumer\s+court\s+jaunga)\b", re.IGNORECASE),
        ],
        HighRiskType.DATA_BREACH: [
            re.compile(r"\b(data\s+leak|data\s+breach|pii\s+exposed|confidential\s+data\s+leaked)\b", re.IGNORECASE),
        ],
    }

    @classmethod
    def analyze(cls, text: str) -> HighRiskAssessment:
        """Scan customer message for high-risk flags, identifying calm high-risk complaints."""
        if not text or not text.strip():
            return HighRiskAssessment(is_high_risk=False, severity="normal")

        clean_text = text.strip()

        # 1. Run Sentiment Classification
        sentiment_res = MultilingualSentimentClassifier.classify(clean_text)
        sentiment_detected = sentiment_res.sentiment

        # 2. Check High-Risk Pattern Matches
        for risk_type, patterns in cls.RISK_PATTERNS.items():
            for pattern in patterns:
                match = pattern.search(clean_text)
                if match:
                    matched_str = match.group(0)

                    # A calm high-risk complaint is one where the emotion is neutral or polite,
                    # but the factual subject matter poses severe legal, security, or financial risk.
                    is_calm = sentiment_detected in [SentimentType.NEUTRAL, SentimentType.POSITIVE]

                    raw_summary = (
                        f"HIGH-RISK DETECTED: type={risk_type.value}, matched='{matched_str}', "
                        f"sentiment={sentiment_detected.value}, is_calm={is_calm}."
                    )
                    masked_summary = mask_sensitive_data(raw_summary)

                    return HighRiskAssessment(
                        is_high_risk=True,
                        risk_type=risk_type,
                        matched_phrase=matched_str,
                        severity="critical",
                        is_calm_complaint=is_calm,
                        sentiment_detected=sentiment_detected,
                        masked_summary=masked_summary,
                    )

        return HighRiskAssessment(
            is_high_risk=False,
            severity="normal",
            sentiment_detected=sentiment_detected,
        )
