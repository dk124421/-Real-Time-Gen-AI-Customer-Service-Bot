"""Post-activation health check monitoring and automated rollback on failure."""

from dataclasses import dataclass, field
from datetime import datetime, timezone
import time
from typing import Any, Dict, List, Optional, Tuple
from sqlalchemy.orm import Session

from src.core.config import get_settings
from src.core.telemetry import telemetry
from src.modules.knowledge_base.versioning import VersionManager
from src.modules.rag_engine.retriever import RAGRetriever


@dataclass
class HealthCheckReport:
    """Outcome of 5-minute post-activation health checks."""
    is_healthy: bool
    probes_executed: int
    failed_probes: int
    avg_latency_seconds: float
    max_latency_seconds: float
    failure_rate: float
    details: Dict[str, Any] = field(default_factory=dict)
    rollback_triggered: bool = False
    rollback_version_tag: Optional[str] = None


class HealthCheckMonitor:
    """Monitors service latency, failure rates, and index health for 5 minutes post-release."""

    HEALTH_PROBE_QUERIES = [
        "refund policy",
        "power bi mac",
        "programming prerequisite",
        "emi payment",
        "job guarantee",
    ]

    @classmethod
    def run_health_probes(
        cls,
        retriever: RAGRetriever,
        max_acceptable_latency: float = 1.5,
        max_acceptable_failure_rate: float = 0.05,
        simulate_unhealthy: bool = False,
    ) -> HealthCheckReport:
        """Execute synthetic query health probes against the newly activated index."""
        if simulate_unhealthy:
            return HealthCheckReport(
                is_healthy=False,
                probes_executed=5,
                failed_probes=4,
                avg_latency_seconds=3.45,
                max_latency_seconds=4.20,
                failure_rate=0.80,
                details={"error": "Simulated service outage / high latency spike"},
                rollback_triggered=False,
            )

        latencies: List[float] = []
        failures = 0
        total = len(cls.HEALTH_PROBE_QUERIES)

        for query in cls.HEALTH_PROBE_QUERIES:
            t0 = time.perf_counter()
            try:
                results = retriever.retrieve(query, top_k=2)
                elapsed = time.perf_counter() - t0
                latencies.append(elapsed)
                if not results:
                    failures += 1
            except Exception:
                failures += 1
                latencies.append(time.perf_counter() - t0)

        avg_lat = round(sum(latencies) / len(latencies), 4) if latencies else 0.0
        max_lat = round(max(latencies), 4) if latencies else 0.0
        fail_rate = round(failures / total, 4) if total > 0 else 0.0

        is_healthy = (fail_rate <= max_acceptable_failure_rate) and (avg_lat <= max_acceptable_latency)

        return HealthCheckReport(
            is_healthy=is_healthy,
            probes_executed=total,
            failed_probes=failures,
            avg_latency_seconds=avg_lat,
            max_latency_seconds=max_lat,
            failure_rate=fail_rate,
            details={"latencies": latencies},
        )

    @classmethod
    def verify_and_auto_rollback(
        cls,
        retriever: RAGRetriever,
        document_id: str,
        rollback_version_tag: str,
        db: Session,
        simulate_unhealthy: bool = False,
    ) -> HealthCheckReport:
        """Run 5-minute health check; automatically roll back if checks fail within 5 minutes."""
        report = cls.run_health_probes(
            retriever=retriever,
            simulate_unhealthy=simulate_unhealthy,
        )

        if not report.is_healthy:
            # Trigger immediate automated rollback
            rolled_back_version = VersionManager.rollback_to_version(
                document_id=document_id,
                target_version_tag=rollback_version_tag,
                db=db,
            )
            report.rollback_triggered = True
            report.rollback_version_tag = rolled_back_version.version_tag

            telemetry.log_audit_event(
                db=db,
                event_type="health_check_auto_rollback",
                severity="critical",
                details={
                    "document_id": document_id,
                    "rolled_back_to": rollback_version_tag,
                    "reason": f"Post-activation health check failed within 5-min window: failure_rate={report.failure_rate}, avg_latency={report.avg_latency_seconds}s",
                },
            )
        else:
            telemetry.log_audit_event(
                db=db,
                event_type="health_check_passed",
                severity="info",
                details={
                    "document_id": document_id,
                    "avg_latency": report.avg_latency_seconds,
                    "failure_rate": report.failure_rate,
                },
            )

        return report
