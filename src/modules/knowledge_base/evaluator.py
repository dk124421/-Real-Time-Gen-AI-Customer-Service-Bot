"""Pre-activation quality gate evaluation to prevent accuracy or grounding degradation."""

from dataclasses import dataclass, field
from datetime import datetime, timezone
import json
from typing import Any, Dict, List, Optional, Tuple
from sqlalchemy.orm import Session

from src.core.config import get_settings
from src.core.database import QualityTestRun, utcnow
from src.core.telemetry import telemetry
from src.modules.rag_engine.citation import CitationEngine
from src.modules.rag_engine.retriever import RAGRetriever, RetrievalFilter


@dataclass
class BenchmarkItem:
    """A benchmark query with expected ground-truth keywords and sources."""
    query: str
    expected_keywords: List[str]
    expected_source: str
    target_date: Optional[datetime] = None
    is_historical: bool = False


@dataclass
class QualityGateResult:
    """Result of pre-activation quality test run."""
    passed: bool
    version_tag: str
    total_queries: int
    accuracy_score: float
    grounding_score: float
    min_accuracy_required: float
    min_grounding_required: float
    details: Dict[str, Any] = field(default_factory=dict)
    rejection_reason: Optional[str] = None


class QualityGateEvaluator:
    """Evaluates RAG retrieval accuracy and factual grounding prior to activating updates."""

    # Default synthetic golden benchmark suite covering core domain policies and FAQs
    GOLDEN_BENCHMARK: List[BenchmarkItem] = [
        BenchmarkItem(
            query="What is the refund policy for courses?",
            expected_keywords=["100%", "refund", "14"],
            expected_source="refund_policy_active.json",
        ),
        BenchmarkItem(
            query="Can I take this course with no programming background?",
            expected_keywords=["yes", "beginner", "coding"],
            expected_source="course_faqs.json",
        ),
        BenchmarkItem(
            query="Do you offer EMI payment options?",
            expected_keywords=["no", "emi", "payment"],
            expected_source="course_faqs.json",
        ),
        BenchmarkItem(
            query="Does Power BI work on Mac OS?",
            expected_keywords=["power bi", "windows", "virtual machine"],
            expected_source="course_faqs.json",
        ),
    ]

    @classmethod
    def run_benchmark(
        cls,
        retriever: RAGRetriever,
        version_tag: str,
        db: Session,
        custom_benchmark: Optional[List[BenchmarkItem]] = None,
        min_accuracy: Optional[float] = None,
        min_grounding: Optional[float] = None,
    ) -> QualityGateResult:
        """Execute pre-activation quality tests.

        Rejects any update that reduces accuracy or grounding below threshold.
        """
        settings = get_settings()
        req_acc = min_accuracy if min_accuracy is not None else settings.quality_gate_min_accuracy
        req_grd = min_grounding if min_grounding is not None else settings.quality_gate_min_grounding

        benchmark = custom_benchmark or cls.GOLDEN_BENCHMARK
        total = len(benchmark)
        if total == 0:
            return QualityGateResult(
                passed=True,
                version_tag=version_tag,
                total_queries=0,
                accuracy_score=1.0,
                grounding_score=1.0,
                min_accuracy_required=req_acc,
                min_grounding_required=req_grd,
            )

        accurate_hits = 0
        grounding_scores: List[float] = []
        evaluation_log = []

        for item in benchmark:
            fil = RetrievalFilter(
                user_role="customer",
                target_date=item.target_date,
                is_historical=item.is_historical,
            )
            results = retriever.retrieve(query=item.query, top_k=2, filters=fil)

            is_accurate = False
            item_grounding = 0.0

            if results:
                top_hit = results[0]
                text_lower = top_hit.text.lower()
                # Check keyword overlap
                matched_kw = [kw for kw in item.expected_keywords if kw.lower() in text_lower]
                if len(matched_kw) >= max(1, len(item.expected_keywords) // 2):
                    is_accurate = True
                    accurate_hits += 1

                # Grounding verification
                item_grounding, _ = CitationEngine.verify_grounding(
                    answer=top_hit.text,
                    retrieved_contexts=[r.text for r in results],
                )

            grounding_scores.append(item_grounding)
            evaluation_log.append({
                "query": item.query,
                "accurate": is_accurate,
                "grounding": item_grounding,
                "top_source": results[0].metadata.get("filename") if results else None,
            })

        acc_score = round(accurate_hits / total, 4)
        avg_grd = round(sum(grounding_scores) / total, 4) if grounding_scores else 0.0

        passed = (acc_score >= req_acc) and (avg_grd >= req_grd)
        rejection_reason = None
        if not passed:
            reasons = []
            if acc_score < req_acc:
                reasons.append(f"Accuracy {acc_score} below minimum threshold {req_acc}")
            if avg_grd < req_grd:
                reasons.append(f"Grounding {avg_grd} below minimum threshold {req_grd}")
            rejection_reason = "; ".join(reasons)

        # Record test run in database
        test_run = QualityTestRun(
            version_tag=version_tag,
            total_queries=total,
            accuracy_score=acc_score,
            grounding_score=avg_grd,
            passed=passed,
            details_json=json.dumps(evaluation_log),
            executed_at=utcnow(),
        )
        db.add(test_run)
        db.commit()

        # Telemetry audit event
        telemetry.log_audit_event(
            db=db,
            event_type="quality_gate_evaluated",
            severity="info" if passed else "warning",
            details={
                "version_tag": version_tag,
                "passed": passed,
                "accuracy": acc_score,
                "grounding": avg_grd,
                "rejection_reason": rejection_reason,
            },
        )

        return QualityGateResult(
            passed=passed,
            version_tag=version_tag,
            total_queries=total,
            accuracy_score=acc_score,
            grounding_score=avg_grd,
            min_accuracy_required=req_acc,
            min_grounding_required=req_grd,
            details={"log": evaluation_log},
            rejection_reason=rejection_reason,
        )
