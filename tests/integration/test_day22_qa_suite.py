"""Day 22 Complete Functionality, Regression, UI, API & Cross-Module QA Test Suite."""

from datetime import datetime, timedelta, timezone
import json
from pathlib import Path
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import Session, sessionmaker
from streamlit.testing.v1 import AppTest

from src.app.api.main import app
from src.app.orchestrator import CustomerServiceOrchestrator
from src.core.config import get_settings
from src.core.database import Base, TicketRecord, get_db

BASE_DIR = Path(__file__).resolve().parent.parent.parent


# ==============================================================================
# 1. Live Streamlit UI Smoke & Chat Flow Test (AppTest)
# ==============================================================================

def test_streamlit_ui_loads_and_processes_chat():
    """Run main_dashboard.py via Streamlit AppTest and verify live chat submission renders cleanly."""
    at = AppTest.from_file(str(BASE_DIR / "src" / "app" / "ui" / "main_dashboard.py"), default_timeout=20)
    at.run()

    assert not at.exception
    assert len(at.tabs) == 4
    assert len(at.metric) == 4

    # Submit a real user query via the chat_input widget
    at.chat_input[0].set_value("What is your refund policy?").run()
    assert not at.exception
    assert len(at.chat_message) >= 2


# ==============================================================================
# 2. All Six End-to-End Integration Flows + Verified Bug Regression Checks
# ==============================================================================

def test_flow1_rag_auto_historical_date_and_full_kb_bootstrap(db_session: Session):
    """Natural-language historical queries resolve past policies; docs & guides are indexed."""
    orch = CustomerServiceOrchestrator(load_default_datasets=True)

    # Current question -> 2026 active policy
    res_cur = orch.handle_chat_message(
        customer_id="QA-RAG-01",
        message="What is your refund policy?",
        db_session=db_session,
        current_time=datetime(2026, 12, 8, 11, 0, tzinfo=timezone.utc),
    )
    assert res_cur.is_refusal is False
    assert "14 calendar days" in res_cur.reply_text

    # Natural-language historical question WITHOUT manual is_historical flag
    res_hist = orch.handle_chat_message(
        customer_id="QA-RAG-02",
        message="What was the refund policy on 2024-06-15?",
        db_session=db_session,
        current_time=datetime(2026, 12, 8, 11, 5, tzinfo=timezone.utc),
    )
    assert res_hist.is_refusal is False
    assert "7 calendar days" in res_hist.reply_text

    # Troubleshooting guide loaded via expanded bootstrap
    res_guide = orch.handle_chat_message(
        customer_id="QA-RAG-03",
        message="How do I troubleshoot Power BI or Python installation issues?",
        db_session=db_session,
        current_time=datetime(2026, 12, 8, 11, 10, tzinfo=timezone.utc),
    )
    assert res_guide.is_refusal is False
    assert len(res_guide.citations) >= 1

    # Unsupported out-of-domain query -> explicit refusal
    res_oos = orch.handle_chat_message(
        customer_id="QA-RAG-04",
        message="What is the Martian orbital transfer tax deduction policy?",
        db_session=db_session,
        current_time=datetime(2026, 12, 8, 11, 15, tzinfo=timezone.utc),
    )
    assert res_oos.is_refusal is True


def test_flow2_real_png_ocr_extraction_and_validation(tmp_path):
    """RapidOCR reads synthetic PNG invoice & screenshot and matches OCR-collapsed product names."""
    orch = CustomerServiceOrchestrator(load_default_datasets=False)

    # 1. PNG Invoice check
    inv_png = BASE_DIR / "datasets" / "sample_invoices" / "invoice_valid_ORD99182.png"
    assert inv_png.exists()

    out_inv = orch.process_multimodal_upload(
        file_path=inv_png,
        customer_message="My invoice shows Rs. 4999 for Data Science Bootcamp order ORD-99182.",
    )
    assert out_inv.status == "COMPLETED"
    assert out_inv.extracted_evidence.order_id == "ORD-99182"
    assert out_inv.extracted_evidence.amount == 4999.0
    assert out_inv.extracted_evidence.product_info == "Data Science Bootcamp"

    # 2. PNG Screenshot check (handles GenerativeAlCourse OCR glyph quirk)
    err_png = BASE_DIR / "datasets" / "sample_screenshots" / "error_dialog_503.png"
    assert err_png.exists()
    out_err = orch.process_multimodal_upload(file_path=err_png)
    assert out_err.status == "COMPLETED"
    assert out_err.extracted_evidence.error_code is not None
    assert out_err.extracted_evidence.product_info == "Generative AI Course"

    # 3. Missing file -> failure status
    missing_out = orch.process_multimodal_upload(tmp_path / "does_not_exist.png")
    assert missing_out.status == "REJECTED_UNSAFE"


def test_flow3_unresolved_conversation_missing_info_then_ticket_created(db_session: Session):
    """Unresolved chat with missing contact waits for clarification, then creates SLA-tracked ticket."""
    orch = CustomerServiceOrchestrator(load_default_datasets=True)
    t0 = datetime(2026, 12, 8, 10, 0, tzinfo=timezone.utc)

    r1 = orch.handle_chat_message(
        customer_id="QA-TCK-01",
        message="Hi, my name is Priya Nair. My order ORD-55110 for Power BI Masterclass fails to open.",
        db_session=db_session,
        current_time=t0,
    )
    sid = r1.session_id

    # Attempt ticket creation with missing email/phone -> PENDING_CUSTOMER_INFO
    pending = orch.create_ticket_from_session(sid, db_session=db_session, current_time=t0)
    assert pending["status"] == "PENDING_CUSTOMER_INFO"
    assert "contact_details" in pending["missing_fields"]

    # Provide email in turn 2 -> ticket creation succeeds cleanly
    orch.handle_chat_message(
        customer_id="QA-TCK-01",
        message="You can reach me at priya.nair@example.com.",
        db_session=db_session,
        current_time=t0 + timedelta(minutes=2),
    )
    created = orch.create_ticket_from_session(sid, db_session=db_session, current_time=t0 + timedelta(minutes=2))
    assert created["status"] == "CREATED"
    assert created["ticket_number"].startswith("TICK-")
    assert "priya.nair@example.com" not in created["handoff_summary"]
    assert "[MASKED_EMAIL]" in created["handoff_summary"]

    # Unknown session ID -> FAILED error
    bad = orch.create_ticket_from_session("non-existent-session", db_session=db_session)
    assert bad["status"] == "FAILED"


def test_flow4_and_5_multilingual_entity_invariance_and_name_protection():
    """EntityInvarianceProtector safeguards customer names alongside orders, dates, and products."""
    from src.modules.conversation.entity_invariance import EntityInvarianceProtector
    from src.modules.conversation.normalizer import InputNormalizer

    text = "My name is Tanisha Soni. Check refudn for ORD-99182 on 2026-12-08 for Data Science Bootcamp."
    protected, placeholders = EntityInvarianceProtector.protect_entities(text)
    assert "Tanisha Soni" not in protected
    assert "ORD-99182" not in protected
    assert "2026-12-08" not in protected
    assert "Data Science Bootcamp" not in protected

    normalized, _ = InputNormalizer.normalize(text)
    assert "refund" in normalized
    assert "Tanisha Soni" in normalized
    assert "ORD-99182" in normalized
    assert "2026-12-08" in normalized
    assert "Data Science Bootcamp" in normalized


def test_flow6_kb_update_live_retrieval_and_rollback_vector_eviction(db_session: Session, tmp_path):
    """Approved KB update becomes retrievable; failed/rolled-back update is evicted cleanly from VectorStore."""
    orch = CustomerServiceOrchestrator(load_default_datasets=True)
    doc_path = tmp_path / "qa_live_policy.json"

    # 1. Deploy v1.0 inside maintenance window -> retrievable
    v1_data = {
        "metadata": {
            "title": "QA Live Update Policy",
            "version": "1.0",
            "product": "All Courses",
            "region": "Global",
            "access_level": "public",
            "effective_date": "2026-01-01T00:00:00Z",
            "expiry_date": "2027-12-31T23:59:59Z",
        },
        "content": "QA Verified Rule Alpha: Enrolled students receive a 30-day sandbox lab extension.",
    }
    doc_path.write_text(json.dumps(v1_data), encoding="utf-8")
    rel_v1 = orch.deploy_kb_document(doc_path, db_session=db_session, simulate_window=True)
    assert rel_v1.status == "ACTIVATED"

    ans_v1 = orch.assistant.answer_question("What is QA Verified Rule Alpha sandbox lab extension?", user_role="customer")
    assert "30-day sandbox lab extension" in ans_v1.answer

    # 2. Deploy v2.0 with simulated health check failure -> ROLLED_BACK and evicted from VectorStore!
    v2_data = dict(v1_data)
    v2_data["metadata"] = dict(v1_data["metadata"], version="2.0")
    v2_data["content"] = "QA Faulty Rule Beta: 999-day unlimited extension (must be rolled back)."
    doc_path.write_text(json.dumps(v2_data), encoding="utf-8")

    rel_v2 = orch.deploy_kb_document(
        doc_path,
        db_session=db_session,
        simulate_window=True,
        simulate_unhealthy=True,
    )
    assert rel_v2.status == "ROLLED_BACK"

    # Verify faulty v2 text was evicted and v1 was restored cleanly in VectorStore!
    all_texts = " ".join(e.text for e in orch.vector_store.entries.values())
    assert "QA Faulty Rule Beta" not in all_texts
    assert "30-day sandbox lab extension" in all_texts


# ==============================================================================
# 3. Missing FastAPI Endpoints & Invalid Input Error Handling
# ==============================================================================

@pytest.fixture
def isolated_api_client(tmp_path, monkeypatch):
    """FastAPI TestClient backed by temp SQLite and temp upload/quarantine dirs."""
    db_file = tmp_path / "qa_api.db"
    engine = create_engine(f"sqlite:///{db_file}", connect_args={"check_same_thread": False})
    Base.metadata.create_all(bind=engine)
    TestingSessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)

    # Isolate settings directories so ./data/ is untouched
    orch = CustomerServiceOrchestrator(load_default_datasets=True)
    orch.settings.uploads_dir = tmp_path / "uploads"
    orch.settings.quarantine_dir = tmp_path / "quarantine"
    orch.settings.uploads_dir.mkdir(parents=True, exist_ok=True)
    orch.settings.quarantine_dir.mkdir(parents=True, exist_ok=True)
    orch.retention_manager.target_dir = orch.settings.uploads_dir

    def override_get_db():
        db = TestingSessionLocal()
        try:
            yield db
        finally:
            db.close()

    import src.app.api.main as api_main
    monkeypatch.setattr(api_main, "_orchestrator", orch)
    app.dependency_overrides[get_db] = override_get_db
    with TestClient(app) as client:
        yield client
    app.dependency_overrides.clear()
    Base.metadata.drop_all(bind=engine)
    engine.dispose()


def test_fastapi_additional_endpoints_and_error_cases(isolated_api_client: TestClient, tmp_path):
    """Test /api/v1/kb/deploy, /kb/documents, /retention/purge, /jobs/{id}, and 400/404 errors."""
    # 1. Invalid target_date on /api/v1/chat -> 400 Bad Request
    r_bad_date = isolated_api_client.post(
        "/api/v1/chat",
        json={"customer_id": "C1", "message": "refund policy", "target_date": "not-a-date"},
    )
    assert r_bad_date.status_code == 400

    # 2. Unknown job ID -> 404
    r_missing_job = isolated_api_client.get("/api/v1/multimodal/jobs/JOB-MISSING")
    assert r_missing_job.status_code == 404

    # 3. Unknown session ID on ticket creation -> 404 (agent/admin authorized)
    admin_headers = {"X-API-Key": get_settings().admin_api_key}
    r_missing_sess = isolated_api_client.post(
        "/api/v1/tickets/from-session",
        headers=admin_headers,
        json={"session_id": "unknown-session"},
    )
    assert r_missing_sess.status_code == 404

    # 4. KB deploy non-existent file -> 404 (admin authorized)
    r_kb_missing = isolated_api_client.post(
        "/api/v1/kb/deploy",
        headers=admin_headers,
        json={"file_path": str(tmp_path / "missing.json"), "simulate_window": True},
    )
    assert r_kb_missing.status_code == 404

    # 5. KB deploy valid file + list documents
    kb_doc = tmp_path / "api_kb_policy.json"
    kb_doc.write_text(
        json.dumps({"metadata": {"title": "API KB Rule", "version": "1.0"}, "content": "Valid API KB content."}),
        encoding="utf-8",
    )
    r_kb_ok = isolated_api_client.post(
        "/api/v1/kb/deploy",
        headers=admin_headers,
        json={"file_path": str(kb_doc), "simulate_window": True},
    )
    assert r_kb_ok.status_code == 200
    assert r_kb_ok.json()["status"] == "ACTIVATED"

    r_kb_list = isolated_api_client.get("/api/v1/kb/documents", headers=admin_headers)
    assert r_kb_list.status_code == 200
    assert any(d["filename"] == "api_kb_policy.json" for d in r_kb_list.json()["documents"])

    # 6. Retention purge endpoint (admin authorized)
    r_purge = isolated_api_client.post("/api/v1/multimodal/retention/purge", headers=admin_headers)
    assert r_purge.status_code == 200
    assert "files_deleted" in r_purge.json()
