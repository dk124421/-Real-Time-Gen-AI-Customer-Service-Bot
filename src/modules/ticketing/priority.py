"""Priority calculation engine based on severity, sentiment, waiting time, customer impact, and SLA rules."""

from dataclasses import dataclass
from typing import Optional
import logging

from src.core.config import get_settings
from src.modules.ticketing.models import IssueCategory

logger = logging.getLogger(__name__)


@dataclass
class PriorityAssessment:
    """Outcome of multi-factor ticket priority calculation."""
    priority: str  # "P1", "P2", "P3", "P4"
    sla_hours: float
    score: float
    reasons: list
    severity_level: str
    sentiment_factor: str
    impact_level: str


class PriorityMatrix:
    """Calculates ticket priority (P1-P4) using a multi-factor decision matrix."""

    SEVERITY_SCORES = {
        "critical": 4.0,
        "high": 3.0,
        "medium": 2.0,
        "low": 1.0,
    }

    SENTIMENT_WEIGHTS = {
        "urgent": 2.5,
        "frustrated": 2.0,
        "sarcastic": 1.5,
        "negative": 1.0,
        "neutral": 0.0,
        "positive": -0.5,
    }

    IMPACT_SCORES = {
        "enterprise": 3.0,
        "high": 2.0,
        "medium": 1.0,
        "individual": 0.0,
    }

    @classmethod
    def calculate_priority(
        cls,
        category: Optional[IssueCategory] = None,
        severity: Optional[str] = None,
        sentiment: str = "neutral",
        waiting_time_hours: float = 0.0,
        customer_impact: str = "individual",
        is_high_risk: bool = False,
    ) -> PriorityAssessment:
        """Calculate ticket priority (P1, P2, P3, P4) and associated SLA target hours.

        Factors:
        - Severity (Critical/High/Medium/Low)
        - Sentiment (Urgent/Frustrated/Negative/Neutral/Positive)
        - Waiting time in hours
        - Customer impact level
        - High-risk flags (account breach, duplicate payment, legal threats)
        """
        settings = get_settings()
        reasons = []

        # 1. Infer severity if not explicitly supplied
        effective_sev = (severity or "").lower()
        if not effective_sev:
            if is_high_risk:
                effective_sev = "critical"
                reasons.append("High-risk issue detected (account/payment/legal).")
            elif category in [IssueCategory.PAYMENT_BILLING, IssueCategory.REFUND_REQUEST]:
                effective_sev = "high"
                reasons.append("Payment or billing dispute.")
            elif category == IssueCategory.TECHNICAL_ERROR:
                effective_sev = "high"
                reasons.append("Service outage or technical blocker.")
            elif category in [IssueCategory.ACCOUNT_ACCESS, IssueCategory.COURSE_CONTENT]:
                effective_sev = "medium"
            else:
                effective_sev = "low"

        sev_score = cls.SEVERITY_SCORES.get(effective_sev, 2.0)
        reasons.append(f"Severity: {effective_sev.upper()} (+{sev_score:.1f})")

        # 2. Sentiment weight
        sentiment_clean = sentiment.lower()
        sent_score = cls.SENTIMENT_WEIGHTS.get(sentiment_clean, 0.0)
        if sent_score > 0:
            reasons.append(f"Sentiment weight: {sentiment_clean} (+{sent_score:.1f})")

        # 3. Customer impact weight
        impact_clean = customer_impact.lower()
        impact_score = cls.IMPACT_SCORES.get(impact_clean, 0.0)
        if impact_score > 0:
            reasons.append(f"Customer impact: {impact_clean} (+{impact_score:.1f})")

        # 4. Waiting time escalation
        wait_score = 0.0
        if waiting_time_hours >= 24.0:
            wait_score = 2.5
            reasons.append(f"Waiting time {waiting_time_hours:.1f}h >= 24h (+2.5)")
        elif waiting_time_hours >= 6.0:
            wait_score = 1.5
            reasons.append(f"Waiting time {waiting_time_hours:.1f}h >= 6h (+1.5)")
        elif waiting_time_hours >= 2.0:
            wait_score = 0.5
            reasons.append(f"Waiting time {waiting_time_hours:.1f}h >= 2h (+0.5)")

        total_score = sev_score + sent_score + impact_score + wait_score

        # 5. Evaluate priority tier
        # P1 Conditions:
        # - High risk OR critical severity OR
        # - High severity with urgent/frustrated sentiment OR
        # - Composite score >= 5.5
        if (
            is_high_risk
            or effective_sev == "critical"
            or (effective_sev == "high" and sentiment_clean in ["urgent", "frustrated"])
            or total_score >= 5.5
        ):
            priority = "P1"
            sla_hours = settings.sla_p1_hours  # Default 2.0h
        elif (
            effective_sev == "high"
            or (effective_sev == "medium" and waiting_time_hours >= 24.0)
            or total_score >= 4.5
        ):
            priority = "P2"
            sla_hours = settings.sla_p2_hours  # Default 6.0h
        elif total_score >= 2.5:
            priority = "P3"
            sla_hours = settings.sla_p3_hours  # Default 24.0h
        else:
            priority = "P4"
            sla_hours = settings.sla_p4_hours  # Default 48.0h

        return PriorityAssessment(
            priority=priority,
            sla_hours=sla_hours,
            score=total_score,
            reasons=reasons,
            severity_level=effective_sev,
            sentiment_factor=sentiment_clean,
            impact_level=impact_clean,
        )
