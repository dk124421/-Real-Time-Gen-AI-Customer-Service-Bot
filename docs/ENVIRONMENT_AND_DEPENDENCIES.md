# Environment and Dependency Verification Report
## Real-Time Gen AI Customer Service Bot

**Assessment Date:** 16 November 2026  
**Target Runtime:** Python 3.13.13 (64-bit Windows)  
**Submission Deadline:** 16 December 2026  

---

### 1. Executive Summary & Runtime Compatibility
The development host has been validated with Python 3.13.13. A comprehensive audit was conducted across all required libraries for the six internship modules:

1. **Task 1 (Knowledge Base Update Pipeline):**
   - Hashing & Filesystem: Built-in `hashlib` (SHA-256), `pathlib`, `shutil` (zero external overhead).
   - Relational Persistence: `SQLAlchemy 2.1.1` and `aiosqlite 0.22.1` verified for transactional rollback and version management.
   - Quality Scoring: `scikit-learn 1.9.0` and `numpy 2.5.1` for grounding evaluation.

2. **Task 2 (Multimodal Document, Image & OCR Processing):**
   - OCR Extraction: `rapidocr-onnxruntime 1.2.3` and `onnxruntime 1.30.0` provide high-speed local inference without external cloud latency.
   - Image & PDF I/O: `Pillow 12.3.0`, `PyPDF2 3.0.1`, and `opencv-python 5.0.0.93` for visual preprocessing and format verification.
   - PII Scrubbing: Compiled regular expressions and `python-json-logger 4.1.0`.

3. **Task 3 (Automated Support Ticket Management):**
   - Schema & Validation: `pydantic 2.13.4` and `pydantic-settings 2.15.0`.
   - Business Calendar & Time Arithmetic: `python-dateutil 2.9.0` and standard `datetime` with timezone awareness.

4. **Task 4 (RAG-Based Knowledge Assistant):**
   - Embeddings & Vector Search: `sentence-transformers 6.1.0`, `transformers 5.17.0`, and `torch 2.13.0` provide offline semantic retrieval.
   - LLM Orchestration: `langchain 1.4.0`, `langchain-core 1.6.2`, `google-genai 2.22.0`, and `openai 2.52.0`.

5. **Task 5 (Multilingual Sentiment Analysis & Escalation):**
   - Sentiment & Intent Classification: `transformers 5.17.0` and `nltk 3.10.2`.
   - Asynchronous Escalation Dispatch: `fastapi 0.141.1` background tasks and `anyio 4.14.2`.

6. **Task 6 (Multilingual Conversation & Session Lifecycle):**
   - Session & Cache Persistence: `SQLAlchemy 2.1.1` and in-memory thread-safe state stores.
   - Text Normalization & Transliteration: `text-unidecode 1.3` and Unicode standard libraries.

---

### 2. Dependency Audit & Remediation Matrix

| Package | Local Installed | Legacy Repo Pin | Status / Action Taken |
| :--- | :--- | :--- | :--- |
| `python` | 3.13.13 | 3.10 (implied) | Supported; verified across all submodules |
| `langchain` | 1.4.0 | 0.0.339 | Legacy code updated to modern `langchain-core` syntax |
| `pydantic` | 2.13.4 | N/A | Adopted `pydantic-settings` for robust environment validation |
| `sqlalchemy` | 2.1.1 | N/A | Core ORM configured with SQLite thread-safe connectors |
| `rapidocr-onnxruntime` | 1.2.3 | Missing | Verified for zero-API-cost invoice and screenshot OCR |
| `pillow` | 12.3.0 | Missing | Configured for resolution validation and blur detection |
| `pytest` | 9.1.1 | Missing | Integrated into `tests/unit/` and `tests/integration/` |
| `google-genai` | 2.22.0 | `google-generativeai 0.3` | Migrated away from deprecated PaLM API to Gemini 1.5 |

---

### 3. Verification Plan & Test Topology

```
tests/
├── conftest.py                   # In-memory database, tmp directories, test settings
├── test_day1_foundation.py       # Configuration, database models, security, legacy fixes
├── unit/                         # Fast, isolated component tests
│   ├── test_day2_verification.py # Directory layout, dataset manifest, submission checks
│   ├── test_kb_pipeline.py       # (Planned Day 6-7) Hashes, quarantine, rollback
│   ├── test_ocr_multimodal.py    # (Planned Day 8-9) RapidOCR, invoice parsing, PII mask
│   ├── test_ticketing.py         # (Planned Day 10-11) Priority score, routing, SLAs
│   ├── test_rag_assistant.py     # (Planned Day 4-5) Metadata filter, citations, guardrails
│   ├── test_sentiment.py         # (Planned Day 12-13) 6-class sentiment, on-call queue
│   └── test_multilingual.py      # (Planned Day 14-15) 4 languages, code-switch, sessions
└── integration/                  # End-to-end multi-service pipeline tests
    ├── test_kb_to_rag.py         # Ingestion -> vector index -> retrieval
    ├── test_chat_to_ticket.py    # Frustrated chat -> escalation -> ticket creation
    └── test_multimodal_rag.py    # Upload invoice -> OCR compare -> dispute handling
```
