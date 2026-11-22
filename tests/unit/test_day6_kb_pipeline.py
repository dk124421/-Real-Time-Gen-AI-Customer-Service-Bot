"""Unit tests for Day 6: Document Validation, Duplicate Detection, Versioning, Quarantine, and Rollback."""

import json
from pathlib import Path
import pytest

from src.core.database import DocumentRecord, DocumentVersion, QuarantineRecord
from src.modules.knowledge_base.pipeline import IngestionPipeline
from src.modules.knowledge_base.quarantine import QuarantineManager
from src.modules.knowledge_base.validator import DocumentValidator
from src.modules.knowledge_base.versioning import VersionManager

BASE_DIR = Path(__file__).resolve().parent.parent.parent


# --- 1. Document Validator Tests ---
def test_validator_valid_json_document():
    path = BASE_DIR / "datasets" / "policies" / "refund_policy_active.json"
    res = DocumentValidator.validate(path)
    assert res.is_valid is True
    assert res.file_hash != ""
    assert res.file_size_bytes > 0
    assert res.extracted_metadata.get("version") == "2.0"


def test_validator_empty_file_rejected(tmp_path):
    empty_file = tmp_path / "empty.txt"
    empty_file.write_text("", encoding="utf-8")
    res = DocumentValidator.validate(empty_file)
    assert res.is_valid is False
    assert res.error_type == "EMPTY_FILE"


def test_validator_corrupt_json_rejected(tmp_path):
    corrupt_json = tmp_path / "broken.json"
    corrupt_json.write_text("{ this is not valid json :", encoding="utf-8")
    res = DocumentValidator.validate(corrupt_json)
    assert res.is_valid is False
    assert res.error_type == "MALFORMED_CONTENT"


def test_validator_unsupported_extension_rejected(tmp_path):
    bad_ext = tmp_path / "script.sh"
    bad_ext.write_text("echo hello", encoding="utf-8")
    res = DocumentValidator.validate(bad_ext)
    assert res.is_valid is False
    assert res.error_type == "UNSUPPORTED_FORMAT"


# --- 2. Quarantine Engine Tests ---
def test_quarantine_corrupt_file(tmp_path, db_session):
    bad_file = tmp_path / "corrupt_data.json"
    bad_file.write_text("{broken", encoding="utf-8")

    rec = QuarantineManager.quarantine_file(
        file_path=bad_file,
        reason="MALFORMED_JSON",
        details="Syntax error while parsing JSON root structure",
        db=db_session,
    )
    assert rec.id is not None
    assert rec.filename == "corrupt_data.json"
    assert rec.reason == "MALFORMED_JSON"
    assert rec.quarantine_path is not None
    assert Path(rec.quarantine_path).exists()


# --- 3. Duplicate Detection & Versioning Tests ---
def test_pipeline_new_document_ingestion(tmp_path, db_session):
    test_doc = tmp_path / "terms_of_service.md"
    test_doc.write_text(
        "# Terms of Service\nAll learners must abide by code of conduct.",
        encoding="utf-8",
    )

    pipeline = IngestionPipeline()
    report = pipeline.ingest_file(test_doc, db=db_session)

    assert report.status == "PROCESSED"
    assert report.action == "NEW"
    assert report.version_tag == "v1.0"
    assert report.chunk_count > 0

    saved_doc = db_session.query(DocumentRecord).filter_by(filename="terms_of_service.md").first()
    assert saved_doc is not None
    assert len(saved_doc.versions) == 1
    assert saved_doc.versions[0].is_active is True


def test_pipeline_exact_duplicate_detection(tmp_path, db_session):
    test_doc = tmp_path / "faq_sheet.json"
    test_doc.write_text(
        json.dumps({"content": "FAQ: Can I download videos? Answer: Yes via mobile app."}),
        encoding="utf-8",
    )

    pipeline = IngestionPipeline()
    report1 = pipeline.ingest_file(test_doc, db=db_session)
    assert report1.status == "PROCESSED"
    assert report1.action == "NEW"

    # Ingest the exact same file again
    report2 = pipeline.ingest_file(test_doc, db=db_session)
    assert report2.status == "DUPLICATE"
    assert report2.action == "SKIPPED"
    assert "Exact content hash matches" in report2.message


def test_pipeline_modified_document_versioning(tmp_path, db_session):
    doc_path = tmp_path / "warranty_policy.json"
    doc_path.write_text(
        json.dumps({
            "metadata": {"version": "1.0", "title": "Hardware Warranty"},
            "content": "Original policy: 30 days warranty coverage.",
        }),
        encoding="utf-8",
    )

    pipeline = IngestionPipeline()
    rep1 = pipeline.ingest_file(doc_path, db=db_session)
    assert rep1.action == "NEW"
    assert rep1.version_tag == "v1.0"

    # Modify document content
    doc_path.write_text(
        json.dumps({
            "metadata": {"version": "2.0", "title": "Hardware Warranty"},
            "content": "Updated policy: Extended 90 days warranty coverage.",
        }),
        encoding="utf-8",
    )

    rep2 = pipeline.ingest_file(doc_path, db=db_session)
    assert rep2.status == "PROCESSED"
    assert rep2.action == "MODIFIED"
    assert rep2.version_tag == "2.0"

    # Verify database state
    doc_record = db_session.query(DocumentRecord).filter_by(filename="warranty_policy.json").first()
    versions = VersionManager.list_document_versions(doc_record.id, db=db_session)
    assert len(versions) == 2

    active_ver = VersionManager.get_active_version(doc_record.id, db=db_session)
    assert active_ver.version_tag == "2.0"
    assert active_ver.is_active is True

    # Previous version must be inactive
    v1 = next(v for v in versions if v.version_tag == "v1.0")
    assert v1.is_active is False


# --- 4. Atomic Rollback Tests ---
def test_version_rollback(tmp_path, db_session):
    doc_path = tmp_path / "sla_rules.json"
    doc_path.write_text(
        json.dumps({"metadata": {"version": "1.0"}, "content": "SLA target: 4 hours."}),
        encoding="utf-8",
    )
    pipeline = IngestionPipeline()
    pipeline.ingest_file(doc_path, db=db_session)

    # Ingest version 2.0
    doc_path.write_text(
        json.dumps({"metadata": {"version": "2.0"}, "content": "SLA target: 2 hours."}),
        encoding="utf-8",
    )
    pipeline.ingest_file(doc_path, db=db_session)

    doc_record = db_session.query(DocumentRecord).filter_by(filename="sla_rules.json").first()
    assert VersionManager.get_active_version(doc_record.id, db=db_session).version_tag == "2.0"

    # Roll back to version 1.0
    rolled_back = VersionManager.rollback_to_version(
        document_id=doc_record.id,
        target_version_tag="v1.0",
        db=db_session,
    )
    assert rolled_back.version_tag == "v1.0"
    assert rolled_back.is_active is True

    # Version 2.0 must now be inactive
    v2 = next(v for v in doc_record.versions if v.version_tag == "2.0")
    assert v2.is_active is False
