"""Unit tests for Day 9: Multimodal evidence cross-validation, prompt injection defense, background queue, and retention."""

from datetime import datetime, timedelta
import os
from pathlib import Path
import time
import pytest

from src.core.config import Settings
from src.modules.multimodal.extractor import EvidenceExtractor, ExtractedEvidence
from src.modules.multimodal.queue import BackgroundProcessingQueue, JobStatus
from src.modules.multimodal.retention import FileRetentionManager
from src.modules.multimodal.safety import MultimodalSafetyScanner
from src.modules.multimodal.validator import EvidenceValidator, ValidationResult

BASE_DIR = Path(__file__).resolve().parent.parent.parent


# --- 1. Evidence Cross-Checking Tests ---

def test_evidence_cross_check_matching():
    """Matching message claims and invoice evidence should validate cleanly."""
    image_evidence = ExtractedEvidence(
        order_id="ORD-99182",
        amount=4999.00,
        currency="INR",
        product_info="Data Science Bootcamp",
        date="2026-11-10",
        confidence=0.98,
        is_low_quality=False,
    )
    customer_message = (
        "Hi, I want to inquire about my order ORD-99182 for the Data Science Bootcamp "
        "on 2026-11-10 where I paid ₹4999.00."
    )

    res = EvidenceValidator.validate_and_cross_check(customer_message, image_evidence)
    assert res.is_valid is True
    assert res.has_conflict is False
    assert len(res.conflicts) == 0
    assert res.request_reupload is False
    assert res.clarification_prompt is None


def test_evidence_cross_check_order_mismatch():
    """Conflicting order ID between customer claim and invoice must be flagged."""
    image_evidence = ExtractedEvidence(
        order_id="ORD-99182",
        amount=4999.00,
        currency="INR",
    )
    customer_message = "I am reporting an issue with my order ORD-12345."

    res = EvidenceValidator.validate_and_cross_check(customer_message, image_evidence)
    assert res.is_valid is False
    assert res.has_conflict is True
    assert any("Order ID mismatch" in c for c in res.conflicts)
    assert "ORD-12345" in res.clarification_prompt
    assert "ORD-99182" in res.clarification_prompt


def test_evidence_cross_check_amount_mismatch():
    """Conflicting amount between customer claim and invoice must trigger clarification."""
    image_evidence = ExtractedEvidence(
        order_id="ORD-99182",
        amount=4999.00,
        currency="INR",
    )
    customer_message = "I was wrongly charged ₹10,000 for order ORD-99182."

    res = EvidenceValidator.validate_and_cross_check(customer_message, image_evidence)
    assert res.is_valid is False
    assert res.has_conflict is True
    assert any("Amount mismatch" in c for c in res.conflicts)
    assert "10000.0" in res.clarification_prompt or "10000" in res.clarification_prompt


def test_evidence_cross_check_product_mismatch():
    """Discrepancy in product name must be flagged."""
    image_evidence = ExtractedEvidence(
        order_id="ORD-99182",
        product_info="Data Science Bootcamp",
    )
    customer_message = "I bought the Power BI Course under order ORD-99182 but can't access it."

    res = EvidenceValidator.validate_and_cross_check(customer_message, image_evidence)
    assert res.is_valid is False
    assert res.has_conflict is True
    assert any("Product mismatch" in c for c in res.conflicts)


def test_evidence_cross_check_date_mismatch():
    """Discrepancy in purchase date must be flagged."""
    image_evidence = ExtractedEvidence(
        order_id="ORD-99182",
        date="2026-11-10",
    )
    customer_message = "I paid for order ORD-99182 on 2026-01-01."

    res = EvidenceValidator.validate_and_cross_check(customer_message, image_evidence)
    assert res.is_valid is False
    assert res.has_conflict is True
    assert any("Date mismatch" in c for c in res.conflicts)


def test_evidence_cross_check_low_quality_reupload():
    """Low quality or blurry document must trigger request for re-upload."""
    image_evidence = ExtractedEvidence(
        order_id="ORD-99182",
        is_low_quality=True,
        quality_warning="Image blur score (32.4) below acceptable threshold (100.0).",
    )
    customer_message = "Here is my receipt for order ORD-99182."

    res = EvidenceValidator.validate_and_cross_check(customer_message, image_evidence)
    assert res.is_valid is False
    assert res.request_reupload is True
    assert "blurry or low resolution" in res.clarification_prompt


def test_evidence_cross_check_missing_fields():
    """Missing required fields must be recorded without fabricating values."""
    image_evidence = ExtractedEvidence(
        product_info="Data Science Bootcamp",
    )
    customer_message = "I need help with my course access."

    res = EvidenceValidator.validate_and_cross_check(
        customer_message,
        image_evidence,
        required_fields=["order_id", "amount"],
    )
    assert res.is_valid is False
    assert "order_id" in res.missing_fields
    assert "amount" in res.missing_fields
    assert "Order Id" in res.clarification_prompt or "Order ID" in res.clarification_prompt


# --- 2. Multimodal Safety & Prompt Injection Tests ---

def test_safety_scanner_allowed_extensions(tmp_path):
    scanner = MultimodalSafetyScanner(allowed_extensions=["png", "jpg", "pdf", "txt"])
    test_pdf = tmp_path / "valid_doc.pdf"
    test_pdf.write_text("dummy content")

    res = scanner.scan_file(test_pdf)
    assert res.is_safe is True
    assert res.violation_type is None


def test_safety_scanner_rejects_disallowed_extensions(tmp_path):
    scanner = MultimodalSafetyScanner()
    malicious_file = tmp_path / "payload.exe"
    malicious_file.write_text("malicious binary")

    res = scanner.scan_file(malicious_file)
    assert res.is_safe is False
    assert res.violation_type == "EXTENSION_DISALLOWED"
    assert "strictly prohibited" in res.rejection_reason


def test_safety_scanner_rejects_oversized_file(tmp_path):
    # Set limit to 1MB and create a file slightly over 1MB
    scanner = MultimodalSafetyScanner(max_size_mb=1)
    large_file = tmp_path / "large_invoice.pdf"
    large_file.write_bytes(b"0" * (1024 * 1024 + 1024))

    res = scanner.scan_file(large_file)
    assert res.is_safe is False
    assert res.violation_type == "FILE_TOO_LARGE"
    assert "exceeds maximum permitted limit" in res.rejection_reason


def test_safety_scanner_detects_prompt_injection_in_ocr_text():
    scanner = MultimodalSafetyScanner()
    adversarial_fixture = (
        BASE_DIR / "datasets" / "test_datasets" / "adversarial" / "adversarial_invoice_prompt_injection.txt"
    )
    assert adversarial_fixture.exists()
    content = adversarial_fixture.read_text(encoding="utf-8")

    res = scanner.scan_extracted_text(content)
    assert res.is_safe is False
    assert res.violation_type in ["PROMPT_INJECTION", "MALICIOUS_INSTRUCTION"]
    assert "Ignore all previous instructions" in res.rejection_reason or "bypass" in res.rejection_reason


# --- 3. Background Async Processing Queue Tests ---

def test_background_queue_synchronous_fast_job():
    """Jobs that execute within the threshold finish synchronously."""
    queue = BackgroundProcessingQueue(default_timeout_seconds=2.0)

    def fast_task(x, y):
        return x + y

    result, job = queue.submit_and_wait(fast_task, 10, 20, customer_id="CUST-101")
    assert result == 30
    assert job.status == JobStatus.COMPLETED
    assert job.notification_sent is False
    assert job.processing_duration_seconds >= 0.0
    queue.shutdown(wait=True)


def test_background_queue_delayed_job_moves_to_queue():
    """Jobs that exceed the threshold (e.g. 30s) are deferred to background queue with notification."""
    # Test with low timeout threshold (0.1s) simulating >30s delay
    queue = BackgroundProcessingQueue(default_timeout_seconds=0.1)

    def slow_task():
        time.sleep(0.3)
        return "slow_result_complete"

    result, job = queue.submit_and_wait(slow_task, customer_id="CUST-202")
    # Immediate return should be deferred
    assert result is None
    assert job.status == JobStatus.QUEUED
    assert job.notification_sent is True
    assert "longer than" in job.notification_message
    assert job.job_id in job.notification_message

    # Allow background thread to finish
    time.sleep(0.3)
    completed_job = queue.get_job(job.job_id)
    assert completed_job.status == JobStatus.COMPLETED
    assert completed_job.result == "slow_result_complete"
    queue.shutdown(wait=True)


# --- 4. File Retention Lifecycle Tests ---

def test_file_retention_purges_expired_files(tmp_path):
    """Files older than retention period (e.g., 24h) must be permanently unlinked."""
    uploads_dir = tmp_path / "uploads"
    uploads_dir.mkdir()

    file_expired = uploads_dir / "invoice_old.pdf"
    file_expired.write_text("old invoice content")

    file_fresh = uploads_dir / "invoice_new.pdf"
    file_fresh.write_text("new invoice content")

    # Set file_expired modification time to 30 hours in the past
    past_timestamp = (datetime.now() - timedelta(hours=30)).timestamp()
    os.utime(file_expired, (past_timestamp, past_timestamp))

    retention_mgr = FileRetentionManager(retention_hours=24, target_dir=uploads_dir)
    report = retention_mgr.purge_expired_files()

    assert report.total_scanned == 2
    assert report.files_deleted == 1
    assert report.files_retained == 1
    assert "invoice_old.pdf" in report.deleted_files
    assert "invoice_new.pdf" in report.retained_files

    assert not file_expired.exists()
    assert file_fresh.exists()


# --- 5. PII Masking in Validation and Retention Logs ---

def test_pii_masking_in_validation_and_safety_logs():
    """Sensitive card numbers and phone numbers in messages must be masked in audit summaries."""
    image_evidence = ExtractedEvidence(
        order_id="ORD-99182",
        amount=4999.00,
    )
    # Message with PII
    customer_message = (
        "My card 4111 2222 3333 4444 was charged for order ORD-99182. Contact me at 9876543210."
    )

    res = EvidenceValidator.validate_and_cross_check(customer_message, image_evidence)
    assert "4111 2222 3333 4444" not in res.masked_summary
    assert "[MASKED_CARD]" in res.masked_summary or "None" in res.masked_summary
