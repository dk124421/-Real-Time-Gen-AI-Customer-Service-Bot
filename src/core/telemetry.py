"""Telemetry and performance monitoring: latency, failure rates, grounding confidence, and escalations."""

from datetime import datetime, timezone
import json
import logging
from typing import Any, Dict, List, Optional
from sqlalchemy.orm import Session

from src.core.database import AuditLog
from src.core.security import mask_sensitive_data

logger = logging.getLogger("telemetry")


class TelemetryTracker:
    """In-memory and persistent tracker for operational and quality metrics."""

    def __init__(self):
        self.request_latencies: List[float] = []
        self.total_requests: int = 0
        self.total_failures: int = 0
        self.grounding_confidences: List[float] = []
        self.total_escalations: int = 0

    def record_request(
        self,
        latency_seconds: float,
        is_failure: bool = False,
        confidence: Optional[float] = None,
        is_escalation: bool = False,
    ):
        """Record telemetry for a single request."""
        self.total_requests += 1
        self.request_latencies.append(latency_seconds)
        if len(self.request_latencies) > 1000:
            self.request_latencies.pop(0)

        if is_failure:
            self.total_failures += 1

        if confidence is not None:
            self.grounding_confidences.append(confidence)
            if len(self.grounding_confidences) > 1000:
                self.grounding_confidences.pop(0)

        if is_escalation:
            self.total_escalations += 1

    def get_metrics_summary(self) -> Dict[str, Any]:
        """Compute summary statistics for active metrics."""
        avg_latency = (
            sum(self.request_latencies) / len(self.request_latencies)
            if self.request_latencies
            else 0.0
        )
        avg_confidence = (
            sum(self.grounding_confidences) / len(self.grounding_confidences)
            if self.grounding_confidences
            else 1.0
        )
        failure_rate = (
            (self.total_failures / self.total_requests)
            if self.total_requests > 0
            else 0.0
        )

        return {
            "total_requests": self.total_requests,
            "total_failures": self.total_failures,
            "failure_rate": round(failure_rate, 4),
            "avg_latency_seconds": round(avg_latency, 4),
            "avg_grounding_confidence": round(avg_confidence, 4),
            "total_escalations": self.total_escalations,
        }

    def log_audit_event(
        self,
        db: Session,
        event_type: str,
        severity: str = "info",
        details: Optional[Dict[str, Any]] = None,
    ) -> AuditLog:
        """Persist a structured audit event to the database."""
        raw_details = json.dumps(details or {}, default=str)
        details_str = mask_sensitive_data(raw_details)
        audit_entry = AuditLog(
            event_type=event_type,
            severity=severity,
            details_json=details_str,
            created_at=datetime.now(timezone.utc),
        )
        db.add(audit_entry)
        db.commit()
        db.refresh(audit_entry)
        return audit_entry


# Global singleton instance
telemetry = TelemetryTracker()
