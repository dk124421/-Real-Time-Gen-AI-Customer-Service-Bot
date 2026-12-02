"""FastAPI REST backend exposing all six customer service bot subsystems."""

from contextlib import asynccontextmanager
from datetime import datetime
from pathlib import Path
import shutil
from typing import Any, Dict, List, Optional
import uuid

from fastapi import Depends, FastAPI, File, Form, HTTPException, UploadFile
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from src.app.orchestrator import CustomerServiceOrchestrator
from src.core.config import get_settings
from src.core.database import AuditLog, DocumentRecord, QuarantineRecord, TicketRecord, get_db, init_db
from src.core.telemetry import telemetry


# Singleton orchestrator shared across API routes
_orchestrator: Optional[CustomerServiceOrchestrator] = None


def get_orchestrator() -> CustomerServiceOrchestrator:
    global _orchestrator
    if _orchestrator is None:
        _orchestrator = CustomerServiceOrchestrator(load_default_datasets=True)
    return _orchestrator


@asynccontextmanager
async def lifespan(app: FastAPI):
    """Initialize database tables and bootstrap vector knowledge base on startup."""
    init_db()
    get_orchestrator()
    yield


app = FastAPI(
    title="Real-Time Gen AI Customer Service Bot API",
    description="Enterprise REST API integrating KB Pipeline, Multimodal OCR, Ticketing & SLA, Temporal RAG, Sentiment/Escalation, and Multilingual Sessions.",
    version="1.0.0",
    lifespan=lifespan,
)


# --- Pydantic Schemas ---

class ChatRequest(BaseModel):
    customer_id: str = Field(..., examples=["CUST-101"])
    message: str = Field(..., min_length=1, examples=["What is your refund policy?"])
    user_role: str = Field(default="customer", examples=["customer"])
    is_historical: bool = False
    target_date: Optional[str] = Field(default=None, examples=["2024-06-15"])
    attachment_path: Optional[str] = None
    auto_escalate_ticket: bool = True


class TicketFromSessionRequest(BaseModel):
    session_id: str
    customer_impact: str = "individual"
    severity: Optional[str] = None
    is_high_risk: bool = False
    force_defaults: bool = False


class KBDeployRequest(BaseModel):
    file_path: str
    simulate_window: bool = False
    simulate_unhealthy: bool = False


# --- Endpoints ---

@app.get("/health")
def health_check():
    """Verify API readiness and vector store document chunk count."""
    orch = get_orchestrator()
    return {
        "status": "healthy",
        "vector_store_chunks": orch.vector_store.count(),
        "supported_languages": orch.session_manager.supported_languages,
        "telemetry": telemetry.get_metrics_summary(),
    }


@app.post("/api/v1/chat")
def chat_endpoint(
    payload: ChatRequest,
    db: Session = Depends(get_db),
):
    """Process a customer message end-to-end across all integrated modules."""
    orch = get_orchestrator()
    parsed_date: Optional[datetime] = None
    if payload.target_date:
        try:
            parsed_date = datetime.fromisoformat(payload.target_date)
        except ValueError as ex:
            raise HTTPException(status_code=400, detail=f"Invalid target_date format (expected ISO): {ex}")

    result = orch.handle_chat_message(
        customer_id=payload.customer_id,
        message=payload.message,
        db_session=db,
        user_role=payload.user_role,
        target_date=parsed_date,
        is_historical=payload.is_historical,
        attachment_path=payload.attachment_path,
        auto_escalate_ticket=payload.auto_escalate_ticket,
    )
    return result.to_dict()


@app.post("/api/v1/multimodal/upload")
async def upload_multimodal_evidence(
    file: UploadFile = File(...),
    customer_message: str = Form(default=""),
    customer_id: Optional[str] = Form(default=None),
):
    """Upload invoice, receipt, PDF, or error screenshot for safety scan, OCR extraction, and cross-checking."""
    orch = get_orchestrator()
    settings = get_settings()
    settings.resolve_paths()

    safe_name = f"{uuid.uuid4().hex[:8]}_{Path(file.filename or 'upload.bin').name}"
    dest_path = settings.uploads_dir / safe_name

    with dest_path.open("wb") as buffer:
        shutil.copyfileobj(file.file, buffer)

    outcome = orch.process_multimodal_upload(
        file_path=dest_path,
        customer_message=customer_message,
        customer_id=customer_id,
    )
    resp = outcome.to_dict()
    resp["stored_filename"] = safe_name
    return resp


@app.get("/api/v1/multimodal/jobs/{job_id}")
def get_background_job_status(job_id: str):
    """Check completion status of a >30s background multimodal task."""
    orch = get_orchestrator()
    job = orch.bg_queue.get_job(job_id)
    if job is None:
        raise HTTPException(status_code=404, detail=f"Job '{job_id}' not found.")
    return job.to_dict()


@app.post("/api/v1/multimodal/retention/purge")
def trigger_retention_purge():
    """Purge uploaded files older than the configured retention window."""
    orch = get_orchestrator()
    return orch.purge_expired_uploads().to_dict()


@app.post("/api/v1/tickets/from-session")
def create_ticket_from_session(
    payload: TicketFromSessionRequest,
    db: Session = Depends(get_db),
):
    """Convert an active/unresolved session into a prioritized, routed, SLA-tracked ticket."""
    orch = get_orchestrator()
    res = orch.create_ticket_from_session(
        session_id=payload.session_id,
        db_session=db,
        customer_impact=payload.customer_impact,
        severity=payload.severity,
        is_high_risk=payload.is_high_risk,
        force_defaults=payload.force_defaults,
    )
    if res.get("status") == "FAILED":
        raise HTTPException(status_code=404, detail=res.get("error", "Ticket creation failed."))
    return res


@app.get("/api/v1/tickets")
def list_tickets(db: Session = Depends(get_db)):
    """List structured support tickets stored in the database."""
    records = db.query(TicketRecord).order_by(TicketRecord.created_at.desc()).limit(50).all()
    return [
        {
            "ticket_number": t.ticket_number,
            "customer_name": t.customer_name,
            "order_id": t.order_id,
            "product_name": t.product_name,
            "priority": t.priority,
            "status": t.status,
            "routed_team": t.routed_team,
            "assigned_agent_id": t.assigned_agent_id,
            "sla_hours": t.sla_hours,
            "sla_deadline": t.sla_deadline.isoformat() if t.sla_deadline else None,
            "sla_breached": t.sla_breached,
            "handoff_summary": t.handoff_summary,
        }
        for t in records
    ]


@app.post("/api/v1/kb/deploy")
def deploy_knowledge_base_update(
    payload: KBDeployRequest,
    db: Session = Depends(get_db),
):
    """Run controlled KB ingestion with quality gate, maintenance window, and 5-minute health check."""
    orch = get_orchestrator()
    file_path = Path(payload.file_path)
    if not file_path.exists():
        raise HTTPException(status_code=404, detail=f"Document not found: {file_path}")

    release = orch.deploy_kb_document(
        file_path=file_path,
        db_session=db,
        simulate_window=payload.simulate_window,
        simulate_unhealthy=payload.simulate_unhealthy,
    )
    return {
        "success": release.success,
        "status": release.status,
        "version_tag": release.version_tag,
        "message": release.message,
    }


@app.get("/api/v1/kb/documents")
def list_kb_documents(db: Session = Depends(get_db)):
    """List managed knowledge base documents and quarantined files."""
    docs = db.query(DocumentRecord).all()
    quarantined = db.query(QuarantineRecord).all()
    return {
        "documents": [
            {
                "id": d.id,
                "filename": d.filename,
                "current_version": d.current_version,
                "status": d.status,
                "file_hash": d.file_hash,
            }
            for d in docs
        ],
        "quarantined": [
            {
                "filename": q.filename,
                "reason": q.reason,
                "details": q.details,
            }
            for q in quarantined
        ],
    }


@app.get("/api/v1/metrics")
def get_telemetry_metrics(db: Session = Depends(get_db)):
    """Retrieve live latency, confidence, failure rate, and recent audit logs."""
    audits = db.query(AuditLog).order_by(AuditLog.created_at.desc()).limit(25).all()
    return {
        "telemetry": telemetry.get_metrics_summary(),
        "recent_audits": [
            {
                "event_type": a.event_type,
                "severity": a.severity,
                "details": a.details_json,
                "created_at": a.created_at.isoformat() if a.created_at else None,
            }
            for a in audits
        ],
    }
