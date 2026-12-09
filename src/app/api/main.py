"""FastAPI REST backend exposing all six customer service bot subsystems."""

from contextlib import asynccontextmanager
from datetime import datetime
from pathlib import Path
import re
import tempfile
from typing import Any, Dict, List, Optional
import uuid

from fastapi import Depends, FastAPI, File, Form, Header, HTTPException, UploadFile
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from src.app.orchestrator import CustomerServiceOrchestrator
from src.core.config import get_settings
from src.core.database import AuditLog, DocumentRecord, QuarantineRecord, TicketRecord, get_db, init_db
from src.core.security import mask_sensitive_data, resolve_api_key_role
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


# --- Auth & Input Safety Helpers ---

def _authenticate_key(x_api_key: Optional[str]) -> Optional[str]:
    settings = get_settings()
    if not settings.require_api_auth:
        return "admin"
    if not x_api_key:
        raise HTTPException(
            status_code=401,
            detail="Authentication required: provide X-API-Key header.",
        )
    role = resolve_api_key_role(
        x_api_key, settings.agent_api_key, settings.admin_api_key
    )
    if role is None:
        raise HTTPException(status_code=403, detail="Invalid API key.")
    return role


def require_agent_or_admin(
    x_api_key: Optional[str] = Header(default=None, alias="X-API-Key"),
) -> str:
    return _authenticate_key(x_api_key)


def require_admin(
    x_api_key: Optional[str] = Header(default=None, alias="X-API-Key"),
) -> str:
    role = _authenticate_key(x_api_key)
    if role != "admin":
        raise HTTPException(status_code=403, detail="Admin privileges required.")
    return role


def _validate_safe_local_path(raw_path: str, allow_temp: bool = True) -> Path:
    """Prevent path traversal and unauthorized reads of secrets or OS system files."""
    if not raw_path or ".." in Path(raw_path).parts:
        raise HTTPException(status_code=400, detail="Disallowed path traversal segment.")

    resolved = Path(raw_path).resolve()
    name_lower = resolved.name.lower()
    if name_lower == ".env" or name_lower.startswith(".env.") or ".git" in resolved.parts:
        raise HTTPException(status_code=403, detail="Access to sensitive configuration files is forbidden.")

    settings = get_settings()
    allowed_roots = [
        settings.base_dir.resolve(),
        settings.uploads_dir.resolve(),
        settings.documents_dir.resolve(),
    ]
    if allow_temp:
        allowed_roots.append(Path(tempfile.gettempdir()).resolve())

    if not any(resolved == root or resolved.is_relative_to(root) for root in allowed_roots):
        raise HTTPException(status_code=400, detail="File path is outside allowed workspace directories.")

    return resolved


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
    x_api_key: Optional[str] = Header(default=None, alias="X-API-Key"),
):
    """Process a customer message end-to-end across all integrated modules."""
    orch = get_orchestrator()
    requested_role = (payload.user_role or "customer").strip().lower()
    if requested_role not in {"customer", "agent", "admin"}:
        raise HTTPException(status_code=400, detail="Unsupported user_role requested.")

    if requested_role != "customer" and get_settings().require_api_auth:
        auth_role = _authenticate_key(x_api_key)
        if requested_role == "admin" and auth_role != "admin":
            raise HTTPException(
                status_code=403,
                detail="Admin privileges required for admin knowledge access.",
            )

    safe_attachment: Optional[Path] = None
    if payload.attachment_path:
        safe_attachment = _validate_safe_local_path(payload.attachment_path, allow_temp=True)

    parsed_date: Optional[datetime] = None
    if payload.target_date:
        try:
            parsed_date = datetime.fromisoformat(payload.target_date)
        except ValueError as ex:
            raise HTTPException(
                status_code=400,
                detail=f"Invalid target_date format (expected ISO): {mask_sensitive_data(str(ex))}",
            )

    result = orch.handle_chat_message(
        customer_id=payload.customer_id,
        message=payload.message,
        db_session=db,
        user_role=requested_role,
        target_date=parsed_date,
        is_historical=payload.is_historical,
        attachment_path=safe_attachment,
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

    raw_filename = Path(file.filename or "upload.bin").name
    clean_filename = re.sub(r"[^A-Za-z0-9._-]", "_", raw_filename)
    safe_name = f"{uuid.uuid4().hex[:8]}_{clean_filename}"
    dest_path = settings.uploads_dir / safe_name

    max_bytes = max(1, settings.max_file_size_mb) * 1024 * 1024
    raw_bytes = await file.read(max_bytes + 1)
    if len(raw_bytes) == 0:
        raise HTTPException(status_code=400, detail="Uploaded file is empty.")
    if len(raw_bytes) > max_bytes:
        raise HTTPException(
            status_code=413,
            detail=f"Uploaded file exceeds maximum allowed size of {settings.max_file_size_mb} MB.",
        )

    dest_path.write_bytes(raw_bytes)

    outcome = orch.process_multimodal_upload(
        file_path=dest_path,
        customer_message=customer_message,
        customer_id=customer_id,
    )
    resp = outcome.to_dict()
    if outcome.status == "REJECTED_UNSAFE":
        dest_path.unlink(missing_ok=True)
        resp["stored_filename"] = None
    else:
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
def trigger_retention_purge(_role: str = Depends(require_admin)):
    """Purge uploaded files older than the configured retention window."""
    orch = get_orchestrator()
    return orch.purge_expired_uploads().to_dict()


@app.post("/api/v1/tickets/from-session")
def create_ticket_from_session(
    payload: TicketFromSessionRequest,
    db: Session = Depends(get_db),
    _role: str = Depends(require_agent_or_admin),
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
def list_tickets(
    db: Session = Depends(get_db),
    _role: str = Depends(require_agent_or_admin),
):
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
            "handoff_summary": mask_sensitive_data(t.handoff_summary or ""),
        }
        for t in records
    ]


@app.post("/api/v1/kb/deploy")
def deploy_knowledge_base_update(
    payload: KBDeployRequest,
    db: Session = Depends(get_db),
    _role: str = Depends(require_admin),
):
    """Run controlled KB ingestion with quality gate, maintenance window, and 5-minute health check."""
    orch = get_orchestrator()
    file_path = _validate_safe_local_path(payload.file_path, allow_temp=True)
    if not file_path.exists():
        raise HTTPException(status_code=404, detail=f"Document not found: {file_path.name}")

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
def list_kb_documents(
    db: Session = Depends(get_db),
    _role: str = Depends(require_agent_or_admin),
):
    """List managed knowledge base documents and quarantined files."""
    docs = db.query(DocumentRecord).all()
    quarantined = db.query(QuarantineRecord).all()
    return {
        "documents": [
            {
                "id": d.id,
                "filename": d.filename,
                "current_version": next(
                    (v.version_tag for v in reversed(d.versions) if v.is_active),
                    d.versions[-1].version_tag if d.versions else "v1.0",
                ),
                "status": d.status,
                "file_hash": d.file_hash,
            }
            for d in docs
        ],
        "quarantined": [
            {
                "filename": q.filename,
                "reason": q.reason,
                "details": mask_sensitive_data(q.details or ""),
            }
            for q in quarantined
        ],
    }


@app.get("/api/v1/metrics")
def get_telemetry_metrics(
    db: Session = Depends(get_db),
    _role: str = Depends(require_agent_or_admin),
):
    """Retrieve live latency, confidence, failure rate, and recent audit logs."""
    audits = db.query(AuditLog).order_by(AuditLog.created_at.desc()).limit(25).all()
    return {
        "telemetry": telemetry.get_metrics_summary(),
        "recent_audits": [
            {
                "event_type": a.event_type,
                "severity": a.severity,
                "details": mask_sensitive_data(a.details_json or ""),
                "created_at": a.created_at.isoformat() if a.created_at else None,
            }
            for a in audits
        ],
    }
