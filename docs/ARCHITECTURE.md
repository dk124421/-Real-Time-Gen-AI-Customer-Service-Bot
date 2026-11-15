# System Architecture Specification
## Real-Time Gen AI Customer Service Bot

### 1. Architectural Vision & Scope
The Real-Time Gen AI Customer Service Bot is a multi-modal, multilingual conversational AI system engineered for enterprise-grade customer support. The system extends the existing repository into a modular service-oriented architecture covering 6 mission-critical capabilities:
1. **Production Knowledge Base Pipeline**: Incremental processing, deduplication, quarantine, quality gates, scheduled maintenance, and rollback.
2. **Multimodal Evidence Processing**: OCR extraction (invoices, receipts, screenshots), discrepancy checks, 30s background queue, and data retention enforcement.
3. **Automated Ticket Management**: Semantic entity extraction, dynamic multi-factor priority scoring, skill-based routing, and business-calendar SLA management with 75% warning and auto-breach escalation.
4. **RAG Knowledge Assistant**: High-precision vector retrieval with temporal policy filtering (historical vs active), conflict resolution, source citations, and hallucination guardrails.
5. **Multilingual Sentiment Analysis**: 6-class sentiment classification, confidence scores, tone adaptation, high-risk detection (account compromise, duplicate payment, legal threats), and on-call routing.
6. **Multilingual Conversation & Session Lifecycle**: 4 languages (English + Hindi, Spanish, French), mixed code-switching, 10-message conversational memory, 30-min session timeout, and 24-hr session summary restoration.

---

### 2. High-Level Component Diagram

```
+-----------------------------------------------------------------------------------+
|                                  Client Layer                                     |
|    Streamlit Unified Web Interface  /  FastAPI REST Endpoints  /  Webhook Ingestion|
+-----------------------------------------------------------------------------------+
                                          |
                                          v
+-----------------------------------------------------------------------------------+
|                                  Security Layer                                   |
|   RBAC  |  Prompt-Injection Scanner  |  PII / Payment Masking  |  Session Context  |
+-----------------------------------------------------------------------------------+
                                          |
       +----------------------------------+----------------------------------+
       |                                  |                                  |
       v                                  v                                  v
+------------------+             +------------------+             +------------------+
|   Conversation   |             |    Multimodal    |             |    Ticketing     |
|     Engine       |             |   OCR Pipeline   |             |   & SLA Engine   |
| (Lang Detect,    |             | (RapidOCR, Image |             | (Priority, Skill |
|  Code-switching, |             |  Verification,   |             |  Routing, SLAs,  |
|  Memory, State)  |             |  Async Worker)   |             |  De-duplication) |
+------------------+             +------------------+             +------------------+
       |                                  |                                  |
       +----------------------------------+----------------------------------+
                                          |
                                          v
+-----------------------------------------------------------------------------------+
|                        Core Intelligence & Orchestration                          |
|         RAG Knowledge Engine        |        Sentiment & Risk Escalator           |
| (Temporal Metadata Filter, Citations,| (6-Class Sentiment, High-Risk Scanner,      |
|  Quality Gate, Version Control)     |  After-Hours On-Call Dispatcher)            |
+-----------------------------------------------------------------------------------+
                                          |
                                          v
+-----------------------------------------------------------------------------------+
|                                Persistence Layer                                  |
|   SQLAlchemy ORM (SQLite / Postgres)  |  Vector Store (FAISS / Local Vector DB)   |
|   Document Versions, Audits, Tickets, |  Quarantine & Retained File Store         |
|   Customer Sessions, Telemetry Logs   |                                           |
+-----------------------------------------------------------------------------------+
```

---

### 3. Detailed Subsystem Responsibilities

#### 3.1 Core Subsystem (`src/core/`)
- **`config.py`**: Centralized configuration management using Pydantic Settings reading from `.env` and environment variables. Provides validation for operational windows, retry intervals, thresholds, and business calendars.
- **`security.py`**:
  - Regular expression and rule-based PII scrubbers (credit cards, phone numbers, email addresses, SSN/IDs).
  - Multi-pattern heuristic and token-level prompt-injection detectors.
  - Role-Based Access Control (`admin`, `agent`, `customer`).
- **`database.py`**: Declarative models using SQLAlchemy:
  - `DocumentRecord` & `DocumentVersion`: Stores document versions, hash checksums, active/quarantine status, and metadata.
  - `QualityTestRun`: Records pre-activation test scores (grounding, retrieval accuracy).
  - `TicketRecord`: Stores structured support tickets, customer metadata, priority, routed agent, and SLA status.
  - `SessionRecord` & `MessageRecord`: Stores session lifecycle, language preferences, message history, and sentiment states.
  - `AuditLog`: Structured audit logs for escalations, health check failures, and rollbacks.
- **`telemetry.py`**: In-memory and persisted metrics collector for request latency, failure counts, grounding confidence, and escalation rates.

#### 3.2 Knowledge Base Pipeline (`src/modules/knowledge_base/`) [Task 1]
- **Hash Tracking**: Computes SHA-256 hashes to process exclusively new or altered documents.
- **Deduplication Engine**: Identifies identical semantic or cryptographic content across documents.
- **Validation & Quarantine**: Detects corrupt files, malicious macros, or missing metadata and quarantines them to a secure directory.
- **Version Control & Rollback**: Manages semantic versions (v1.0, v1.1) and enables single-command atomic rollback to previous stable indexes.
- **Quality Gates**: Executes synthetic test sets evaluating accuracy and grounding threshold before approving updates.
- **Operational Schedule & Maintenance**: Checks scheduled cron/timer triggers, enforces maintenance windows (e.g. 02:00-04:00), and schedules retries at 15, 30, and 60 minutes.
- **Post-Activation Health Checks**: Monitors query failure rate for 5 minutes post-deployment; triggers automated rollback if anomalies exceed threshold.

#### 3.3 Multimodal Processing (`src/modules/multimodal/`) [Task 2]
- **OCR Engine**: RapidOCR ONNX integration for extracting text from invoices, receipts, screenshots, and PDFs.
- **Entity Extraction**: Extracts order IDs, monetary values, dates, items, and error codes without fabricating values.
- **Evidence Cross-Validation**: Validates OCR-extracted details against customer claims; triggers clarification on conflict.
- **Image Quality & Safety Inspector**: Evaluates resolution/blurriness and checks for steganographic or prompt-injection text embedded in images.
- **Asynchronous Task Queue**: Offloads any processing exceeding 30 seconds to background workers and dispatches client notifications.
- **Retention Purge Service**: Automatically removes uploaded media upon expiration of configured retention policy (e.g. 24 hours).

#### 3.4 Automated Support Ticketing (`src/modules/ticketing/`) [Task 3]
- **Information Extractor**: Parses conversation history for mandatory fields: Customer Name, Order ID, Product, Issue, Evidence, and Contact.
- **Priority Calculation Engine**: Evaluates formula:
  $$\text{Priority} = f(\text{Severity}, \text{Sentiment}, \text{Wait Time}, \text{Customer Impact}, \text{SLA Tier})$$
- **Smart Routing**: Dispatches tickets to agents based on matching skill tags, live queue size, and working shift availability.
- **Business-Hours SLA Engine**: Calculates time-to-first-response and time-to-resolution, omitting defined weekends and holidays.
- **SLA Breach Warning & Escalation**: Dispatches warnings at 75% SLA consumption and automatically escalates upon 100% breach.
- **Ticket Clustering & Sanitization**: Groups related issues, separates disparate requests, and produces a masked handoff summary for human agents.

#### 3.5 RAG Knowledge Engine (`src/modules/rag_engine/`) [Task 4]
- **Metadata Enriched Storage**: Encapsulates `document_version`, `product`, `region`, `access_level`, `effective_date`, `expiry_date`.
- **Temporal Filter**:
  - Current queries: $T_{\text{effective}} \le \text{Now} \le T_{\text{expiry}}$.
  - Historical queries: $T_{\text{effective}} \le T_{\text{query\_date}} \le T_{\text{expiry}}$.
- **Conflict Resolution**: Highest version of latest effective policy takes precedence.
- **Source Grounding & Citations**: Attaches canonical file reference and section title to every factual statement.
- **Refusal & Guardrails**: Generates explicit refusal / clarification request when relevant evidence is missing or ambiguous.

#### 3.6 Sentiment Analysis & Escalation (`src/modules/sentiment/`) [Task 5]
- **6-Class Classifier**: Positive, Neutral, Negative, Frustrated, Urgent, Sarcastic.
- **Contextual Memory**: Evaluates trajectory over multi-turn history with confidence scores.
- **Tone Modulation**: Dynamically formats response empathy without altering policies or refund conditions.
- **High-Risk Guard**: Instant escalation on triggers: account compromise, double charge, legal threat.
- **After-Hours Dispatcher**: Urgent items pushed to immediate on-call queue; non-urgent queued for the next working day start.
- **Unresolved Stagnation Trigger**: Auto-escalates any negative session stagnant for $> 15$ minutes.

#### 3.7 Multilingual & Session Management (`src/modules/conversation/`) [Task 6]
- **Language Support**: English, Hindi, Spanish, French.
- **Code-Switching & Switching**: Handles multi-language input and intra-session language transitions.
- **Entity Invariance**: Preserves IDs, dates, numbers, and proper nouns verbatim across translations.
- **Typo & Transliteration Normalizer**: Resolves phonetic transliterations and user self-corrections.
- **Session Lifecycle Manager**:
  - Inactivity timeout: 30 minutes.
  - Session restoration window: 24 hours (restores conversation summary).
  - New session created after 24 hours.

---

### 4. Database Entity Relationships

```
+--------------------+        +---------------------+
|   DocumentRecord   |        |   DocumentVersion   |
+--------------------+        +---------------------+
| id (PK)            | 1    * | id (PK)             |
| filename           |<-------| document_id (FK)    |
| file_hash          |        | version_tag         |
| status             |        | effective_date      |
| is_quarantined     |        | expiry_date         |
+--------------------+        | access_level        |
                              +---------------------+

+--------------------+        +---------------------+
|   SessionRecord    |        |    MessageRecord    |
+--------------------+        +---------------------+
| id (PK)            | 1    * | id (PK)             |
| customer_id        |<-------| session_id (FK)     |
| language           |        | role (user/bot)     |
| last_activity_at   |        | content             |
| is_active          |        | sentiment           |
+--------------------+        | confidence          |
                              +---------------------+

+--------------------+        +---------------------+
|    TicketRecord    |        |      AuditLog       |
+--------------------+        +---------------------+
| id (PK)            |        | id (PK)             |
| session_id (FK)    |        | event_type          |
| customer_name      |        | severity            |
| order_id           |        | details_json        |
| priority (P1-P4)   |        | timestamp           |
| sla_deadline       |        +---------------------+
| sla_status         |
| assigned_agent_id  |
+--------------------+
```
