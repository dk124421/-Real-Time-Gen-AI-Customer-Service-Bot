# Database Schema & Migrations Guide
## Real-Time Gen AI Customer Service Bot (`src/core/database.py`)

**ORM Engine:** SQLAlchemy `2.1.1`  
**Default Database URL:** `sqlite:///./data/app.db` (configurable via `DATABASE_URL` in `.env` for SQLite or PostgreSQL)

---

## 1. Schema Initialization & Migrations

Database tables are managed declaratively via SQLAlchemy `Base.metadata` in [`src/core/database.py`](../src/core/database.py):
- Calling `init_db()` on application startup (executed automatically inside FastAPI `lifespan` and Streamlit `get_shared_orchestrator()`) executes `Base.metadata.create_all(bind=engine)`, idempotently creating all 8 tables and indexes.
- For isolated unit/integration tests, [`tests/conftest.py`](../tests/conftest.py) provisions an isolated in-memory or temporary-file SQLite database per test function and calls `Base.metadata.drop_all(bind=engine)` during teardown.

---

## 2. Table Definitions

### 2.1 `documents` (`DocumentRecord`)
Tracks ingested knowledge base source files and deduplication hashes.

| Column | Type | Constraints | Description |
| :--- | :--- | :--- | :--- |
| `id` | `String(36)` | Primary Key (UUID) | Unique document identifier |
| `filename` | `String(255)` | Not Null | Original filename |
| `file_path` | `String(512)` | Not Null | Local storage path |
| `file_hash` | `String(64)` | Unique, Indexed, Not Null | SHA-256 content checksum |
| `status` | `String(32)` | Indexed, Default `"active"` | `"active"`, `"quarantined"`, `"archived"` |
| `is_quarantined` | `Boolean` | Indexed, Default `False` | Quarantine indicator flag |
| `created_at` | `DateTime(tz)` | Default UTC now | Creation timestamp |
| `updated_at` | `DateTime(tz)` | On update UTC now | Last modified timestamp |

---

### 2.2 `document_versions` (`DocumentVersion`)
Stores immutable version snapshots, temporal policy dates, and RBAC access metadata (`documents` `1 -> *` `document_versions`, `ON DELETE CASCADE`).

| Column | Type | Constraints | Description |
| :--- | :--- | :--- | :--- |
| `id` | `String(36)` | Primary Key (UUID) | Unique version record ID |
| `document_id` | `String(36)` | FK -> `documents.id`, Not Null | Parent document reference |
| `version_tag` | `String(32)` | Indexed, Not Null | Semantic version (e.g., `v1.0`, `v2.0`) |
| `product` | `String(128)` | Indexed, Default `"General"` | Target course or product |
| `region` | `String(64)` | Indexed, Default `"Global"` | Geographic policy scope |
| `access_level` | `String(32)` | Indexed, Default `"public"` | `"public"`, `"internal"`, `"confidential"` |
| `effective_date` | `DateTime(tz)` | Nullable | Policy start validity date |
| `expiry_date` | `DateTime(tz)` | Nullable | Policy expiration date |
| `is_active` | `Boolean` | Indexed, Default `True` | Active release flag (supports rollback) |
| `content_summary` | `Text` | Nullable | Extracted summary text |
| `chunk_count` | `Integer` | Default `0` | Number of indexed vector chunks |
| `created_at` | `DateTime(tz)` | Default UTC now | Release timestamp |

---

### 2.3 `quarantine_records` (`QuarantineRecord`)
Maintains an audit trail of invalid, corrupt, unsupported, or prompt-injected ingestion files.

| Column | Type | Constraints | Description |
| :--- | :--- | :--- | :--- |
| `id` | `String(36)` | Primary Key (UUID) | Record ID |
| `filename` | `String(255)` | Not Null | Rejected file name |
| `file_hash` | `String(64)` | Indexed, Nullable | Checksum of rejected content |
| `quarantine_path` | `String(512)` | Nullable | File location inside `data/quarantine/` |
| `reason` | `String(255)` | Not Null | Rejection reason (`corrupt`, `injection`, `unsupported`) |
| `details` | `Text` | Nullable | Diagnostic message |
| `quarantined_at` | `DateTime(tz)` | Default UTC now | Quarantine timestamp |

---

### 2.4 `quality_test_runs` (`QualityTestRun`)
Records pre-activation KB benchmark accuracy and grounding scores before deployment approval.

| Column | Type | Constraints | Description |
| :--- | :--- | :--- | :--- |
| `id` | `String(36)` | Primary Key (UUID) | Run ID |
| `version_tag` | `String(32)` | Indexed, Not Null | Evaluated KB version tag |
| `total_queries` | `Integer` | Default `0` | Number of benchmark queries executed |
| `accuracy_score` | `Float` | Not Null | Measured retrieval accuracy `[0.0, 1.0]` |
| `grounding_score` | `Float` | Not Null | Measured citation grounding `[0.0, 1.0]` |
| `passed` | `Boolean` | Indexed, Not Null | Gate decision (`True` if thresholds satisfied) |
| `details_json` | `Text` | Default `"{}"` | JSON diagnostic report |
| `executed_at` | `DateTime(tz)` | Default UTC now | Execution timestamp |

---

### 2.5 `chat_sessions` (`SessionRecord`)
Persists isolated customer conversation sessions, inactivity timestamps, and masked 24-hour continuity summaries.

| Column | Type | Constraints | Description |
| :--- | :--- | :--- | :--- |
| `id` | `String(36)` | Primary Key (UUID) | Session ID |
| `customer_id` | `String(128)` | Indexed, Nullable | Customer identifier |
| `language` | `String(16)` | Default `"en"` | Active conversation language (`en`, `es`, `fr`, `hi`) |
| `is_active` | `Boolean` | Indexed, Default `True` | Active flag (set `False` after 30m idle or close) |
| `summary` | `Text` | Nullable | PII-masked summary for 24h restoration |
| `last_activity_at` | `DateTime(tz)` | Indexed, Default UTC now | Last interaction timestamp |
| `created_at` | `DateTime(tz)` | Default UTC now | Session start timestamp |

---

### 2.6 `chat_messages` (`MessageRecord`)
Stores individual user/assistant messages linked to `chat_sessions` (`1 -> *`, `ON DELETE CASCADE`).

| Column | Type | Constraints | Description |
| :--- | :--- | :--- | :--- |
| `id` | `String(36)` | Primary Key (UUID) | Message ID |
| `session_id` | `String(36)` | FK -> `chat_sessions.id`, Not Null | Owning session ID |
| `role` | `String(16)` | Not Null | `"user"`, `"assistant"`, or `"system"` |
| `content` | `Text` | Not Null | Message text |
| `language` | `String(16)` | Default `"en"` | Detected turn language |
| `sentiment` | `String(32)` | Default `"neutral"` | Classified 6-class sentiment |
| `sentiment_confidence` | `Float` | Default `1.0` | Confidence score |
| `is_flagged_high_risk` | `Boolean` | Indexed, Default `False` | High-risk security/legal flag |
| `created_at` | `DateTime(tz)` | Default UTC now | Message timestamp |

---

### 2.7 `support_tickets` (`TicketRecord`)
Tracks structured support tickets, priority tiers, routing assignments, business-calendar SLAs, and masked handoffs (`chat_sessions.id` FK with `ON DELETE SET NULL`).

| Column | Type | Constraints | Description |
| :--- | :--- | :--- | :--- |
| `id` | `String(36)` | Primary Key (UUID) | Internal ticket ID |
| `ticket_number` | `String(64)` | Unique, Indexed, Not Null | Human-readable ID (`TICK-YYYYMMDD-XXXXXX`) |
| `session_id` | `String(36)` | FK -> `chat_sessions.id`, Nullable | Originating session ID |
| `customer_name` | `String(128)` | Nullable | Extracted customer name |
| `customer_email` | `String(128)` | Nullable | Customer contact email |
| `customer_phone` | `String(64)` | Nullable | Customer contact phone |
| `order_id` | `String(64)` | Indexed, Nullable | Extracted order/invoice ID |
| `product_name` | `String(128)` | Nullable | Associated course or product |
| `issue_summary` | `Text` | Not Null | Synthesized problem statement |
| `evidence_files_json` | `Text` | Default `"[]"` | JSON array of attached filenames |
| `priority` | `String(16)` | Indexed, Default `"P3"` | `"P1"`, `"P2"`, `"P3"`, `"P4"` |
| `status` | `String(32)` | Indexed, Default `"open"` | `"open"`, `"in_progress"`, `"escalated"`, `"resolved"`, `"closed"` |
| `assigned_agent_id` | `String(64)` | Nullable | Routed specialist ID |
| `routed_team` | `String(64)` | Default `"general_support"` | Target team or `"on_call_queue"` |
| `sla_hours` | `Float` | Default `24.0` | Target SLA resolution hours |
| `sla_deadline` | `DateTime(tz)` | Nullable | Business-calendar computed deadline |
| `sla_warned` | `Boolean` | Default `False` | Set `True` at 75% SLA consumption |
| `sla_breached` | `Boolean` | Indexed, Default `False` | Set `True` upon SLA breach |
| `handoff_summary` | `Text` | Nullable | PII-masked specialist handoff summary |
| `created_at` | `DateTime(tz)` | Default UTC now | Ticket creation timestamp |
| `resolved_at` | `DateTime(tz)` | Nullable | Resolution timestamp |

---

### 2.8 `audit_logs` (`AuditLog`)
Immutable audit log recording escalations, KB retries, post-activation rollbacks, and security alerts.

| Column | Type | Constraints | Description |
| :--- | :--- | :--- | :--- |
| `id` | `String(36)` | Primary Key (UUID) | Log entry ID |
| `event_type` | `String(64)` | Indexed, Not Null | e.g., `ESCALATION`, `update_retry_scheduled` |
| `severity` | `String(16)` | Indexed, Default `"info"` | `"info"`, `"warning"`, `"error"`, `"critical"` |
| `details_json` | `Text` | Default `"{}"` | JSON event metadata (PII-masked) |
| `created_at` | `DateTime(tz)` | Default UTC now | Event timestamp |
