"""Unit tests for Day 7: Quality Gates, Maintenance Windows, Retry Scheduler (15, 30, 60m), and Health Checks with Auto-Rollback."""

from datetime import datetime, time, timezone
import json
from pathlib import Path
import pytest

from src.core.database import QualityTestRun
from src.modules.knowledge_base.evaluator import (
    BenchmarkItem,
    QualityGateEvaluator,
)
from src.modules.knowledge_base.health import HealthCheckMonitor
from src.modules.knowledge_base.release_manager import ReleaseManager
from src.modules.knowledge_base.scheduler import UpdateScheduler
from src.modules.rag_engine.chunker import TextChunker
from src.modules.rag_engine.document_loader import DocumentLoader
from src.modules.rag_engine.embeddings import EmbeddingEngine
from src.modules.rag_engine.retriever import RAGRetriever
from src.modules.rag_engine.vector_store import VectorStore

BASE_DIR = Path(__file__).resolve().parent.parent.parent


@pytest.fixture
def base_kb_environment(db_session):
    """Set up a populated vector store and retriever for quality testing."""
    embedding_engine = EmbeddingEngine(force_fallback=True)
    store = VectorStore(embedding_engine=embedding_engine)
    chunker = TextChunker(chunk_size=400, chunk_overlap=40)

    # Ingest core datasets
    policies_dir = BASE_DIR / "datasets" / "policies"
    store.add_chunks(chunker.chunk_documents(DocumentLoader.load_directory(policies_dir)))

    faq_path = BASE_DIR / "datasets" / "product_faqs" / "course_faqs.json"
    store.add_chunks(chunker.chunk_documents(DocumentLoader.load_file(faq_path)))

    retriever = RAGRetriever(vector_store=store, embedding_engine=embedding_engine)
    return store, retriever


# --- 1. Quality Gate Evaluator Tests ---
def test_quality_gate_passes_healthy_dataset(base_kb_environment, db_session):
    _, retriever = base_kb_environment
    result = QualityGateEvaluator.run_benchmark(
        retriever=retriever,
        version_tag="v2.0",
        db=db_session,
        min_accuracy=0.75,
        min_grounding=0.70,
    )
    assert result.passed is True
    assert result.accuracy_score >= 0.75
    assert result.grounding_score >= 0.70

    # Verify recorded test run in database
    saved_run = db_session.query(QualityTestRun).filter_by(version_tag="v2.0").first()
    assert saved_run is not None
    assert saved_run.passed is True


def test_quality_gate_rejects_degraded_dataset(base_kb_environment, db_session):
    """Quality gate must reject an update that fails to meet accuracy or grounding thresholds."""
    _, retriever = base_kb_environment

    degraded_benchmark = [
        BenchmarkItem(
            query="What is the refund policy?",
            expected_keywords=["unobtainium_currency", "martian_interstellar_escrow"],
            expected_source="refund_policy_active.json",
        )
    ]
    result = QualityGateEvaluator.run_benchmark(
        retriever=retriever,
        version_tag="v9.9-degraded",
        db=db_session,
        custom_benchmark=degraded_benchmark,
        min_accuracy=0.85,
        min_grounding=0.80,
    )
    assert result.passed is False
    assert result.rejection_reason is not None
    assert "below minimum threshold" in result.rejection_reason


# --- 2. Maintenance Window Gatekeeper Tests ---
def test_maintenance_window_gate():
    # Outside window (e.g. 12:00 noon when window is 02:00-04:00)
    allowed, msg = UpdateScheduler.check_maintenance_window_gate(
        simulate_window=False,
        check_time=time(12, 0),
    )
    assert allowed is False
    assert "outside maintenance window" in msg

    # Inside window (e.g. 03:00 AM)
    allowed_in, msg_in = UpdateScheduler.check_maintenance_window_gate(
        simulate_window=False,
        check_time=time(3, 0),
    )
    assert allowed_in is True
    assert "MAINTENANCE_WINDOW_OPEN" in msg_in

    # Simulated window (override for testing or emergency maintenance)
    allowed_sim, msg_sim = UpdateScheduler.check_maintenance_window_gate(simulate_window=True)
    assert allowed_sim is True
    assert "SIMULATED" in msg_sim


# --- 3. Update Scheduler Retry Tests (15, 30, 60 minutes) ---
def test_update_scheduler_retries(db_session):
    scheduler = UpdateScheduler(retry_intervals=[15, 30, 60])

    # First failure -> retry in 15 minutes
    res1 = scheduler.schedule_retry("job_101", current_attempt=0, error_message="Network outage", db=db_session)
    assert res1.status == "RETRY_SCHEDULED"
    assert res1.delay_minutes == 15
    assert res1.current_attempt == 1

    # Second failure -> retry in 30 minutes
    res2 = scheduler.schedule_retry("job_101", current_attempt=1, error_message="Database locked", db=db_session)
    assert res2.status == "RETRY_SCHEDULED"
    assert res2.delay_minutes == 30
    assert res2.current_attempt == 2

    # Third failure -> retry in 60 minutes
    res3 = scheduler.schedule_retry("job_101", current_attempt=2, error_message="Service unavailable", db=db_session)
    assert res3.status == "RETRY_SCHEDULED"
    assert res3.delay_minutes == 60
    assert res3.current_attempt == 3

    # Fourth failure -> exhausted
    res4 = scheduler.schedule_retry("job_101", current_attempt=3, error_message="Fatal error", db=db_session)
    assert res4.status == "EXHAUSTED"
    assert res4.delay_minutes == 0


# --- 4. Health Checks & Automated Rollback Tests ---
def test_post_activation_health_check_healthy(base_kb_environment, db_session):
    _, retriever = base_kb_environment
    report = HealthCheckMonitor.verify_and_auto_rollback(
        retriever=retriever,
        document_id="doc_test_123",
        rollback_version_tag="v1.0",
        db=db_session,
        simulate_unhealthy=False,
    )
    assert report.is_healthy is True
    assert report.rollback_triggered is False
    assert report.failure_rate == 0.0


def test_post_activation_health_check_auto_rollback_on_failure(tmp_path, base_kb_environment, db_session):
    """If health checks fail within 5 minutes, system must automatically roll back."""
    store, retriever = base_kb_environment

    # Ingest document version 1.0
    doc_file = tmp_path / "payment_faq.json"
    doc_file.write_text(json.dumps({"metadata": {"version": "1.0"}, "content": "Version 1.0 content"}), encoding="utf-8")
    rel_mgr = ReleaseManager(vector_store=store)
    rel1 = rel_mgr.deploy_document_update(doc_file, db=db_session, simulate_window=True)
    assert rel1.success is True

    # Ingest version 2.0 with simulated post-activation failure
    doc_file.write_text(json.dumps({"metadata": {"version": "2.0"}, "content": "Version 2.0 content"}), encoding="utf-8")
    rel2 = rel_mgr.deploy_document_update(
        doc_file,
        db=db_session,
        simulate_window=True,
        simulate_unhealthy=True,  # Simulate outage / health failure within 5 min
    )
    assert rel2.success is False
    assert rel2.status == "ROLLED_BACK"
    assert "automatically rolled back" in rel2.message
    assert rel2.health_report.rollback_triggered is True


# --- 5. End-to-End Release Manager Tests ---
def test_release_manager_blocked_outside_window(tmp_path, base_kb_environment, db_session):
    store, _ = base_kb_environment
    doc_file = tmp_path / "release_test.json"
    doc_file.write_text(json.dumps({"content": "Test document"}), encoding="utf-8")

    rel_mgr = ReleaseManager(vector_store=store)
    # simulate_window=False ensures maintenance window gate evaluates real time
    res = rel_mgr.deploy_document_update(doc_file, db=db_session, simulate_window=False)

    # At 14:00 (outside 02:00 - 04:00 window), it must be blocked from activation
    assert res.status == "BLOCKED_WINDOW"
    assert "outside maintenance window" in res.message
