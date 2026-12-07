# Comprehensive Internship Project Report
## Real-Time Gen AI Customer Service Bot

**Candidate:** Tanisha Soni  
**Repository:** `https://github.com/dk124421/-Real-Time-Gen-AI-Customer-Service-Bot.git`  
**Submission Deadline:** 16 December 2026  

---

## 1. Executive Summary & Project Objectives

This project delivers an enterprise-ready **Real-Time Gen AI Customer Service Bot** engineered in Python 3.13 across six cohesive, production-hardened subsystems. Moving beyond basic FAQ bots, the platform solves real operational challenges in customer support automation: controlled knowledge base lifecycle management, multimodal invoice/screenshot verification with OCR, business-calendar SLA ticketing, temporal & access-controlled Retrieval-Augmented Generation (RAG), multilingual sentiment/high-risk escalation, and isolated multi-language conversation sessions.

---

## 2. System Architecture & Technology Stack

- **Backend API & Orchestration:** Python `3.13.13`, FastAPI (`0.141.1`), Uvicorn, Pydantic Settings v2 (`CustomerServiceOrchestrator` in `src/app/orchestrator.py`)
- **Frontend Web Dashboard:** Streamlit (`1.60.0`) (`src/app/ui/main_dashboard.py`)
- **Database & Persistence:** SQLAlchemy (`2.1.1`) ORM with SQLite (`data/app.db`) / PostgreSQL compatibility across 8 normalized relational tables
- **Multimodal & Vision OCR:** `RapidOCR` ONNX Runtime, `Pillow`, `opencv-python`, `PyPDF2`
- **Retrieval & Embeddings:** Thread-safe vector store (`VectorStore`) supporting deterministic 384-dimensional offline fallback and semantic embedding adapters
- **Automated Verification:** `pytest 9.1.1` + FastAPI `TestClient` (206 automated tests)

See [`docs/ARCHITECTURE.md`](ARCHITECTURE.md) and [`docs/DATABASE_SCHEMA.md`](DATABASE_SCHEMA.md) for full entity relationship diagrams and subsystem boundaries.

---

## 3. Implementation of the Six Core Modules

### Module 1: Knowledge Base Update Pipeline (`src/modules/knowledge_base/`)
- **Deduplication & Quarantine:** Computes SHA-256 checksums (`validator.py`) to skip identical documents, increments versions cleanly upon modification (`versioning.py`), and isolates empty, corrupt, or unsupported files inside `data/quarantine/` with DB tracking (`quarantine.py`).
- **Lifecycle Safety Gates:** Enforces benchmark accuracy (`>= 0.85`) and grounding (`>= 0.80`) before activation (`evaluator.py`), gates releases inside configurable `02:00`–`04:00` maintenance windows, schedules backoff retries at `15, 30, 60` minutes (`scheduler.py`), and executes 5-minute health checks triggering automatic version rollback on failures (`health.py`).

### Module 2: Multimodal Document, Image & OCR Processing (`src/modules/multimodal/`)
- **Quality & Safety Screening:** Evaluates image blur (Laplacian variance) and minimum resolution (`image_quality.py`), blocks prohibited executables and oversized payloads, and scans extracted OCR text for hidden prompt injections (`safety.py`).
- **Zero-Hallucination Extraction & Cross-Validation:** Extracts `order_id`, `date`, `amount`, `currency`, `product_info`, and `error_code` (`extractor.py`) strictly leaving absent fields as `None`. Cross-checks customer claims against extracted evidence (`validator.py`) to request clarification on discrepancies.
- **Async Queue & Retention:** Moves tasks exceeding `30` seconds into `BackgroundProcessingQueue` with customer notifications (`queue.py`) and permanently purges expired uploads after `24` hours (`retention.py`).

### Module 3: Automated Support Ticket Management (`src/modules/ticketing/`)
- **Parsing & Clarification Loops:** Extracts customer, order, product, error codes, and contact info (`parser.py`), iteratively prompting for missing mandatory details before creating `TicketRecord` entries (`generator.py`).
- **Priority, Routing & Calendar SLA:** Computes `P1`–`P4` tiers from severity, sentiment, wait time, impact, and risk (`priority.py`); dispatches to specialists by skills, workload capacity, and business hours (`routing.py`); calculates SLA deadlines excluding configured weekends and holidays with `75%` warnings, auto-escalation on breach, and runtime rule updates (`sla.py`).
- **Deduplication & Masked Handoffs:** Merges identical requests, clusters related product issues, separates unrelated inquiries (`deduplication.py`), and scrubs sensitive credentials/PII in handoff summaries.

### Module 4: Temporal & Access-Controlled RAG Assistant (`src/modules/rag_engine/`)
- **Metadata & Temporal Resolution:** Stores `version`, `product`, `region`, `access_level`, `effective_date`, and `expiry_date`. Selects the newest active policy for current questions while ignoring expired or future drafts, and accurately resolves point-in-time historical dates (`retriever.py`).
- **Citations & Security Guardrails:** Binds source citations (`citation.py`) to every factual answer, blocks direct/multilingual prompt injections, neutralizes embedded document instructions, enforces RBAC (`customer` vs `agent` vs `admin`), and refuses queries lacking verified evidence (`guardrails.py`).

### Module 5: Multilingual Sentiment & Escalation (`src/modules/sentiment/`)
- **6-Class Classification & Tone Modulation:** Classifies `positive`, `neutral`, `negative`, `frustrated`, `urgent`, and `sarcastic` messages across EN, ES, FR, and HI/Hinglish (`classifier.py`), tracks consecutive negatives (`history.py`), and adapts response empathy/urgency while keeping business policies 100% verbatim (`tone_modulator.py`).
- **Risk Detection, Queues & Audits:** Flags account compromise, duplicate charges, data breaches, and legal threats—even when phrased calmly (`high_risk.py`). Auto-escalates on repeated distress or 15-minute unresolved stagnation (`escalation.py`), dispatches after-hours urgent issues to `on_call_queue` vs next working day (`on_call.py`), and records masked DB `AuditLog` entries (`audit.py`).

### Module 6: Multilingual Conversation & Session Lifecycle (`src/modules/conversation/`)
- **Code-Switching & Entity Invariance:** Supports EN, ES, FR, and HI/Hinglish (`multilingual.py`), normalizes spelling typos and Hinglish transliterations (`normalizer.py`) while protecting names, order IDs, dates, amounts, and products verbatim (`entity_invariance.py`). Disaggregates multi-intent messages (`multi_request.py`) and handles customer self-corrections (`correction.py`).
- **Context & Session Isolation:** Retains `>= 10` turns per isolated session (`context.py`), enforces 30-minute inactivity expiration, restores masked summaries when customers return within 24 hours, and starts clean sessions beyond 24 hours (`session_manager.py`).

---

## 4. Security Hardening, Datasets & Verification

- **Security Controls (`src/core/security.py`):** Regex scrubbing for credit cards, bank accounts, CVVs, Bearer tokens, SSNs, API keys, emails, and phones; RBAC isolation; and multilingual prompt-injection screening.
- **Datasets (`datasets/`):** Organized into all 9 required subdirectories containing strictly synthetic and open-licensed samples (`datasets/README.md`, `docs/DATASETS_PLAN.md`) ready for Google Drive archival.
- **Automated Verification (`docs/TEST_RESULTS.md`):** **206 / 206 automated tests passing (100%)** covering unit suites (`tests/test_day1_foundation.py`, `tests/unit/`), FastAPI & orchestrator E2E tests (`tests/integration/test_day16_end_to_end.py`), and hidden evaluation stress tests (`tests/integration/test_day17_hidden_evaluations.py`).

---

## 5. Submission Readiness Summary

- **Code, Tests & Documentation:** Complete, verified (`206/206` tests), and pushed to `https://github.com/dk124421/-Real-Time-Gen-AI-Customer-Service-Bot.git`; `README.md`, `requirements.txt`, `.env.example`, `docs/API_DOCUMENTATION.md`, `docs/DATABASE_SCHEMA.md`, `docs/TEST_RESULTS.md`, `DEMO_VIDEO_SCRIPT.md`, and `FINAL_SUBMISSION_CHECKLIST.md` verified.
- **Manual Final Actions Required Before 16 December 2026:**
  1. Verify Public (or mentor read) visibility on `https://github.com/dk124421/-Real-Time-Gen-AI-Customer-Service-Bot.git`.
  2. Upload `datasets/` to Google Drive (View-only link) and record the verified URL.
  3. Record and upload the 2–5 minute demo video following `DEMO_VIDEO_SCRIPT.md`.
  4. Enter the WhatsApp-active `+91 XXXXXXXXXX` contact number manually in the internship portal (kept out of source code).
