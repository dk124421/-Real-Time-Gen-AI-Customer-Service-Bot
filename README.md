# Real-Time Gen AI Customer Service Bot

An enterprise-grade, multimodal, multilingual Gen AI Customer Service Bot built in Python 3.13 with FastAPI, SQLAlchemy, RapidOCR, Sentence/Vector RAG, and Streamlit. Developed for internship submission (**Deadline: 16 December 2026**).

---

## Core Modules Implemented

1. **Knowledge Base Update Pipeline (`src/modules/knowledge_base/`)**
   - Incremental processing via SHA-256 checksum deduplication (ignores unchanged files, versions updates as `v1.0` -> `v2.0`).
   - Validation and quarantine handling (`data/quarantine/`) for corrupt, empty, or unsupported documents.
   - Pre-activation quality & grounding evaluation gates (`QualityTestRun`), configurable maintenance window gating (`02:00`–`04:00`), backoff retries (`15, 30, 60` min), and automated rollback on 5-minute health check failures.

2. **Multimodal Evidence & OCR Processing (`src/modules/multimodal/`)**
   - Extracts entities (`order_id`, `date`, `amount`, `currency`, `product_info`, `error_code`) from invoices, receipts, PDFs, and screenshots using `RapidOCR`, `PyPDF2`, and Pillow.
   - Evaluates blur (Laplacian variance) and minimum resolution; rejects unreadable images and requests re-upload.
   - Cross-checks customer message claims against document evidence (`EvidenceValidator`) without inventing missing fields.
   - Blocks disallowed executables and hidden visual prompt injections, defers `> 30s` processing to `BackgroundProcessingQueue`, and purges uploads after retention expiry (`24` hours).

3. **Automated Support Ticket Management (`src/modules/ticketing/`)**
   - Extracts mandatory fields (`customer_name`, contact details, `order_id`/`product_name`, `issue_summary`) from unresolved transcripts with incremental clarification prompts.
   - Calculates priority (`P1`–`P4`) from severity, sentiment, wait time, customer impact, and high-risk exposure.
   - Routes tickets via agent skills, workload balancing, availability, and business hours (`09:00`–`18:00`, Mon–Fri).
   - Tracks business-calendar SLAs excluding configured weekends/holidays, triggers `75%` warnings, auto-escalates on breach, detects duplicates/groups related issues, and scrubs PII in handoff summaries.

4. **Temporal & Access-Controlled RAG Assistant (`src/modules/rag_engine/`)**
   - Stores rich metadata (`version`, `product`, `region`, `access_level`, `effective_date`, `expiry_date`).
   - Filters active policies (`effective_date <= now <= expiry_date`), ignores expired and future-dated drafts on current queries, and resolves historical dates accurately.
   - Enforces RBAC (`customer` vs `agent` vs `admin`), attaches source citations to every answer, refuses unsupported claims, and sanitizes document-embedded prompt injections.

5. **Multilingual Sentiment & Escalation Intelligence (`src/modules/sentiment/`)**
   - Classifies 6 sentiment states (`positive`, `neutral`, `negative`, `frustrated`, `urgent`, `sarcastic`) across English, Spanish, French, and Hindi/Hinglish.
   - Modulates response empathy and urgency without altering underlying policy rules.
   - Escalates immediately on calm or explicit high-risk triggers (account compromise, duplicate payment, legal threats, data breach), repeated negative messages, or 15-minute unresolved stagnation.
   - Routes after-hours critical/urgent escalations to `on_call_queue` and standard complaints to `scheduled_next_working_day`, recording masked `AuditLog` entries.

6. **Multilingual Conversation & Session Lifecycle (`src/modules/conversation/`)**
   - Supports English (`en`), Spanish (`es`), French (`fr`), and Hindi/Hinglish (`hi`), including dynamic code-switching and intra-session language transitions.
   - Preserves names, order IDs, dates, amounts, and product names verbatim across spell correction and Hinglish transliteration normalization.
   - Disaggregates multi-intent messages, handles user corrections, retains `>= 10` context turns per isolated session, expires sessions after `30` minutes idle, restores masked summaries within `24` hours, and starts clean sessions beyond `24` hours.

---

## Project Structure

```text
.
├── .env.example                    # Environment configuration template (no secrets)
├── requirements.txt                # Verified runtime and test dependencies
├── README.md                       # Setup, architecture, and run instructions
├── DEMO_VIDEO_SCRIPT.md            # 2-5 minute walkthrough script
├── DEMO_CHECKLIST.md               # Demonstration verification checklist
├── FINAL_SUBMISSION_CHECKLIST.md   # Master submission readiness tracker
├── datasets/                       # Curated policies, FAQs, invoices, multilingual & adversarial samples
├── docs/                           # Architecture, API, Database Schema, Test Results & Traceability docs
├── src/
│   ├── app/
│   │   ├── orchestrator.py         # Unified multi-module orchestrator
│   │   ├── api/main.py             # FastAPI REST API server
│   │   └── ui/main_dashboard.py    # Streamlit web dashboard
│   ├── core/                       # Settings, SQLAlchemy ORM, security (PII/RBAC/injection), telemetry
│   └── modules/                    # Six modular domain packages
└── tests/
    ├── test_day1_foundation.py     # Core foundation unit suite
    ├── unit/                       # Day 2-15 module unit suites
    └── integration/                # Day 16 E2E & Day 17 hidden evaluation suites
```

---

## Installation & Setup

### 1. Prerequisites
- Python `3.10+` (validated on **Python 3.13.13**)
- Virtual environment recommended

### 2. Install Dependencies
```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt
```

### 3. Configure Environment
Copy `.env.example` to `.env` and populate API keys if using live cloud LLM calls (offline vector/OCR modes operate cleanly with empty keys):
```powershell
Copy-Item .env.example .env
```

---

## Running the Application

### Launch FastAPI Backend
```powershell
uvicorn src.app.api.main:app --reload --port 8000
```
- Interactive Swagger docs: `http://127.0.0.1:8000/docs`
- Health endpoint: `GET http://127.0.0.1:8000/health`

### Launch Streamlit Dashboard UI
```powershell
streamlit run src/app/ui/main_dashboard.py
```

---

## Running Tests

Execute the complete automated test suite (unit + end-to-end integration + hidden evaluation tests):
```powershell
python -m pytest tests/ -v
```
See [`docs/TEST_RESULTS.md`](docs/TEST_RESULTS.md) for the verified breakdown (**206 / 206 passing**).

---

## Key Documentation

- [`docs/ARCHITECTURE.md`](docs/ARCHITECTURE.md) — System architecture & component overview
- [`docs/API_DOCUMENTATION.md`](docs/API_DOCUMENTATION.md) — FastAPI REST endpoints & schemas
- [`docs/DATABASE_SCHEMA.md`](docs/DATABASE_SCHEMA.md) — Relational tables, relationships & initialization
- [`docs/TEST_RESULTS.md`](docs/TEST_RESULTS.md) — Verified test matrix across all 6 modules
- [`docs/REQUIREMENTS_TRACEABILITY.md`](docs/REQUIREMENTS_TRACEABILITY.md) — Task-to-module traceability
- [`datasets/README.md`](datasets/README.md) — Dataset organization & synthetic data privacy rules
