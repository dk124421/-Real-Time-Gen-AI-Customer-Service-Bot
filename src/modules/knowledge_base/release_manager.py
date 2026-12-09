"""Release lifecycle coordinator: Quality gates, maintenance windows, and safe rollout."""

from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path
from typing import Any, Dict, List, Optional
from sqlalchemy.orm import Session

from src.core.telemetry import telemetry
from src.modules.knowledge_base.evaluator import QualityGateEvaluator, QualityGateResult
from src.modules.knowledge_base.health import HealthCheckMonitor, HealthCheckReport
from src.modules.knowledge_base.pipeline import IngestionPipeline, IngestionReport
from src.modules.knowledge_base.scheduler import RetrySchedule, UpdateScheduler
from src.modules.knowledge_base.versioning import VersionManager
from src.modules.rag_engine.retriever import RAGRetriever
from src.modules.rag_engine.vector_store import VectorStore


@dataclass
class ReleaseResult:
    """End-to-end outcome of a knowledge base release attempt."""
    success: bool
    status: str  # ACTIVATED, REJECTED_QUALITY, BLOCKED_WINDOW, ROLLED_BACK, FAILED
    version_tag: Optional[str] = None
    ingestion_report: Optional[IngestionReport] = None
    quality_result: Optional[QualityGateResult] = None
    health_report: Optional[HealthCheckReport] = None
    retry_schedule: Optional[RetrySchedule] = None
    message: str = ""


class ReleaseManager:
    """Orchestrates end-to-end deployment of knowledge base updates with safety gates."""

    def __init__(self, vector_store: VectorStore, chunk_size: int = 500, chunk_overlap: int = 50):
        self.vector_store = vector_store
        self.pipeline = IngestionPipeline(chunk_size=chunk_size, chunk_overlap=chunk_overlap)
        self.scheduler = UpdateScheduler()

    def deploy_document_update(
        self,
        file_path: Path,
        db: Session,
        simulate_window: bool = False,
        simulate_unhealthy: bool = False,
        min_accuracy: Optional[float] = None,
        min_grounding: Optional[float] = None,
    ) -> ReleaseResult:
        """Run safe release lifecycle: Ingest -> Quality Gate -> Maintenance Window -> Health Check."""
        # 1. Pipeline Ingestion & Validation
        ingest_rep = self.pipeline.ingest_file(file_path, db=db)
        if ingest_rep.status in {"QUARANTINED", "FAILED"}:
            return ReleaseResult(
                success=False,
                status="FAILED",
                ingestion_report=ingest_rep,
                message=f"Update failed during ingestion: {ingest_rep.message}",
            )

        if ingest_rep.action == "SKIPPED":  # Duplicate
            return ReleaseResult(
                success=True,
                status="SKIPPED_DUPLICATE",
                version_tag=ingest_rep.version_tag,
                ingestion_report=ingest_rep,
                message=ingest_rep.message,
            )

        # 2. Stage Chunks in Vector Store Temporarily for Evaluation (snapshotting prior entries for clean revert)
        prior_entries_snapshot = {}
        with self.vector_store._lock:
            prior_keys = [
                eid
                for eid, entry in self.vector_store.entries.items()
                if entry.metadata.get("filename") == file_path.name
            ]
            for eid in prior_keys:
                prior_entries_snapshot[eid] = self.vector_store.entries.pop(eid)

        self.vector_store.add_chunks(ingest_rep.chunks)
        staged_chunk_ids = [c.chunk_id for c in ingest_rep.chunks]
        retriever = RAGRetriever(vector_store=self.vector_store)

        def _revert_vector_store():
            with self.vector_store._lock:
                for cid in staged_chunk_ids:
                    self.vector_store.entries.pop(cid, None)
                self.vector_store.entries.update(prior_entries_snapshot)

        # 3. Quality Gate Evaluation
        ver_tag = ingest_rep.version_tag or "v1.0"
        q_result = QualityGateEvaluator.run_benchmark(
            retriever=retriever,
            version_tag=ver_tag,
            db=db,
            min_accuracy=min_accuracy,
            min_grounding=min_grounding,
        )

        if not q_result.passed:
            # Revert staged chunks from vector store and restore previous version
            _revert_vector_store()
            return ReleaseResult(
                success=False,
                status="REJECTED_QUALITY",
                version_tag=ver_tag,
                ingestion_report=ingest_rep,
                quality_result=q_result,
                message=f"Quality gate rejected update: {q_result.rejection_reason}",
            )

        # 4. Maintenance Window Gatekeeper
        in_window, window_msg = self.scheduler.check_maintenance_window_gate(simulate_window=simulate_window)
        if not in_window:
            _revert_vector_store()
            return ReleaseResult(
                success=False,
                status="BLOCKED_WINDOW",
                version_tag=ver_tag,
                ingestion_report=ingest_rep,
                quality_result=q_result,
                message=window_msg,
            )

        # 5. Post-Activation 5-Minute Health Check & Auto-Rollback
        doc_id = ingest_rep.document_id or ""
        rollback_target = "v1.0"
        if doc_id:
            all_vers = VersionManager.list_document_versions(doc_id, db=db)
            if len(all_vers) > 1:
                rollback_target = all_vers[-2].version_tag
            elif all_vers:
                rollback_target = all_vers[0].version_tag

        health_rep = HealthCheckMonitor.verify_and_auto_rollback(
            retriever=retriever,
            document_id=doc_id,
            rollback_version_tag=rollback_target,
            db=db,
            simulate_unhealthy=simulate_unhealthy,
        )

        if health_rep.rollback_triggered:
            _revert_vector_store()
            return ReleaseResult(
                success=False,
                status="ROLLED_BACK",
                version_tag=ver_tag,
                ingestion_report=ingest_rep,
                quality_result=q_result,
                health_report=health_rep,
                message=f"Post-activation health check failed; automatically rolled back to {health_rep.rollback_version_tag}.",
            )

        return ReleaseResult(
            success=True,
            status="ACTIVATED",
            version_tag=ver_tag,
            ingestion_report=ingest_rep,
            quality_result=q_result,
            health_report=health_rep,
            message=f"Update successfully activated during maintenance window (Version {ver_tag}).",
        )
