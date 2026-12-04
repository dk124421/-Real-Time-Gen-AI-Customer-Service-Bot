# API Documentation
## Real-Time Gen AI Customer Service Bot (`src/app/api/main.py`)

**Base URL (Local Development):** `http://127.0.0.1:8000`  
**OpenAPI / Swagger UI:** `GET /docs`  
**Framework:** FastAPI + Pydantic v2 + SQLAlchemy  

---

## 1. Health & Readiness

### `GET /health`
Returns service readiness, bootstrapped vector index size, supported languages, and cumulative telemetry metrics.

**Response (`200 OK`)**
```json
{
  "status": "healthy",
  "vector_store_chunks": 12,
  "supported_languages": ["en", "es", "fr", "hi"],
  "telemetry": {
    "total_requests": 0,
    "total_failures": 0,
    "failure_rate": 0.0,
    "avg_latency_seconds": 0.0,
    "avg_grounding_confidence": 1.0,
    "total_escalations": 0
  }
}
```

---

## 2. Conversational Assistant

### `POST /api/v1/chat`
Executes the unified multi-module pipeline for a customer message: session start/resumption (30m timeout / 24h summary restore), language & code-switching detection, entity invariance normalization, sentiment & high-risk escalation, RBAC & temporal RAG retrieval, source citations, and tone modulation.

**Request Body**
| Field | Type | Required | Default | Description |
| :--- | :--- | :--- | :--- | :--- |
| `customer_id` | `string` | Yes | — | Unique customer identifier for isolated sessions |
| `message` | `string` | Yes | — | Customer message in EN, ES, FR, or HI/Hinglish |
| `user_role` | `string` | No | `"customer"` | RBAC role (`customer`, `agent`, `admin`) |
| `is_historical` | `boolean` | No | `false` | Enable point-in-time historical policy lookup |
| `target_date` | `string` | No | `null` | ISO date string (`YYYY-MM-DD`) when `is_historical=true` |
| `attachment_path` | `string` | No | `null` | Optional server-side path to uploaded evidence |
| `auto_escalate_ticket` | `boolean` | No | `true` | Automatically create P1/P2 ticket if escalated |

**Response (`200 OK`)**
```json
{
  "session_id": "8f21e...",
  "customer_id": "CUST-101",
  "session_status": "NEW_SESSION",
  "reply_text": "...",
  "language": "en",
  "is_code_switched": false,
  "sentiment": "neutral",
  "sentiment_confidence": 0.7,
  "citations": [
    {
      "doc_id": "...",
      "source_file": "refund_policy_active.json",
      "version": "2.0",
      "title": "Course Refund Policy 2026 (Active)",
      "access_level": "public",
      "snippet": "..."
    }
  ],
  "rag_confidence": 0.65,
  "is_refusal": false,
  "is_escalated": false,
  "escalation_details": null,
  "dispatch_details": null,
  "ticket_created": null,
  "preserved_entities": {"order_id": "ORD-99182"},
  "sub_requests_count": 1,
  "restored_summary": null,
  "latency_seconds": 0.0142
}
```

---

## 3. Multimodal OCR & Evidence Processing

### `POST /api/v1/multimodal/upload`
Accepts multipart file upload (`png`, `jpg`, `jpeg`, `pdf`, `txt`) and optional `customer_message` / `customer_id`. Performs executable & size safety scans, image blur/resolution checks, RapidOCR/PDF extraction (deferring tasks `> 30s` to the background queue), visual prompt-injection scanning, zero-hallucination entity extraction, and customer claim cross-checking.

**Form Parameters**
- `file` (`UploadFile`, required)
- `customer_message` (`string`, optional)
- `customer_id` (`string`, optional)

**Response (`200 OK`)**
- `status`: `"COMPLETED"` | `"REJECTED_UNSAFE"` | `"REUPLOAD_REQUIRED"` | `"QUEUED_BACKGROUND"` | `"CONFLICT_DETECTED"`
- `extracted_evidence`: Extracted `order_id`, `date`, `amount`, `currency`, `product_info`, `error_code`, `missing_fields`
- `validation_result`: Mismatch details and PII-masked `masked_summary`
- `background_job`: Async `job_id` and customer notification when queued
- `stored_filename`: Stored temporary upload filename inside `data/uploads/`

### `GET /api/v1/multimodal/jobs/{job_id}`
Polls completion status and extracted output of a deferred background OCR task (`PENDING`, `PROCESSING`, `QUEUED`, `COMPLETED`, `FAILED`). Returns `404` if `job_id` is unknown.

### `POST /api/v1/multimodal/retention/purge`
Triggers immediate retention purge of uploaded artifacts older than `FILE_RETENTION_HOURS` (default `24` hours). Returns a `RetentionReport` detailing scanned, deleted, and retained counts.

---

## 4. Support Ticketing & SLA Management

### `POST /api/v1/tickets/from-session`
Converts an active or unresolved conversation into a structured `TicketRecord` with priority (`P1`–`P4`), skill/workload agent routing, business-calendar SLA deadline, deduplication check, and PII-masked handoff summary.

**Request Body**
```json
{
  "session_id": "uuid",
  "customer_impact": "individual",
  "severity": null,
  "is_high_risk": false,
  "force_defaults": false
}
```
Returns `"CREATED"`, `"PENDING_CUSTOMER_INFO"` (with `missing_fields` and `clarification_prompt`), `"DUPLICATE_MERGED"`, or `404` if session is missing.

### `GET /api/v1/tickets`
Lists up to 50 most recent support tickets ordered by creation timestamp descending, including `ticket_number`, `priority`, `routed_team`, `assigned_agent_id`, `sla_hours`, `sla_deadline`, `sla_breached`, and masked `handoff_summary`.

---

## 5. Knowledge Base Lifecycle

### `POST /api/v1/kb/deploy`
Executes controlled Knowledge Base update deployment for a local file path: validation -> quarantine or SHA-256 deduplication/versioning -> pre-activation quality gate -> maintenance window enforcement (`02:00`–`04:00`) -> 5-minute health check & auto-rollback.

**Request Body**
```json
{
  "file_path": "datasets/policies/refund_policy_active.json",
  "simulate_window": true,
  "simulate_unhealthy": false
}
```
Returns `404` if `file_path` does not exist; otherwise returns `success`, `status` (`ACTIVATED`, `SKIPPED_DUPLICATE`, `REJECTED_QUALITY`, `BLOCKED_WINDOW`, `ROLLED_BACK`, `FAILED`), `version_tag`, and `message`.

### `GET /api/v1/kb/documents`
Returns all managed `documents` (with `current_version`, `status`, `file_hash`) and `quarantined` records.

---

## 6. Monitoring & Audit Telemetry

### `GET /api/v1/metrics`
Returns real-time operational telemetry (`total_requests`, `total_failures`, `failure_rate`, `avg_latency_seconds`, `avg_grounding_confidence`, `total_escalations`) alongside the 25 most recent `AuditLog` entries.
