# Demonstration Video Script & Recording Blueprint
## Real-Time Gen AI Customer Service Bot

**Recommended Duration:** 2–5 minutes (Target: ~4:15)  
**Target Audience:** Technical Evaluation Committee & Mentors  
**Presenter:** Tanisha Soni  

---

### Timeline Overview
| Scene | Topic | Target Duration |
| :--- | :--- | :--- |
| **Scene 1** | Project Introduction, Objectives & Architecture | 0:00 – 0:40 (40s) |
| **Scene 2** | Knowledge Base Pipeline, Maintenance Windows & Rollback | 0:40 – 1:15 (35s) |
| **Scene 3** | Multimodal OCR, Evidence Cross-Check & Async Queue | 1:15 – 1:55 (40s) |
| **Scene 4** | Automated Support Ticketing, Routing & SLA Tracking | 1:55 – 2:35 (40s) |
| **Scene 5** | RAG Assistant, Temporal Metadata Filtering & Citations | 2:35 – 3:15 (40s) |
| **Scene 6** | Multilingual Sentiment, High-Risk Escalation & Sessions | 3:15 – 4:00 (45s) |
| **Scene 7** | Quality Assurance, Test Suite & Closing Summary | 4:00 – 4:30 (30s) |

---

### Pre-Recording Launch Commands
Open two terminals inside the repository root:
1. **Launch FastAPI Backend (optional Swagger demonstration on `/docs`):**
   ```powershell
   uvicorn src.app.api.main:app --reload --port 8000
   ```
2. **Launch Streamlit Unified Web UI (primary screen for Scenes 1–6):**
   ```powershell
   streamlit run src/app/ui/main_dashboard.py
   ```

---

### Scene-by-Scene Script

#### Scene 1: Introduction & Architecture (0:00 – 0:40)
- **Visual:** Screen displaying the running Streamlit app (`src/app/ui/main_dashboard.py`) showing the live KPI header bar (`Total requests`, `Avg latency`, `Avg grounding`, `Total escalations`), followed by a quick view of [`docs/ARCHITECTURE.md`](docs/ARCHITECTURE.md).
- **Spoken Script:**
  > "Hello, I am Tanisha Soni, presenting the Real-Time Gen AI Customer Service Bot for our internship submission. This solution integrates six modular subsystems into one unified orchestrator: an automated knowledge base update pipeline, multimodal RapidOCR processing, SLA-driven support ticketing, temporal RAG with source citations, 6-class multilingual sentiment analysis with escalation, and isolated multi-language session lifecycle management. The application is powered by Python 3.13, FastAPI, SQLAlchemy, RapidOCR, and Streamlit."

#### Scene 2: Knowledge Base Update Pipeline & Monitoring (0:40 – 1:15)
- **Visual:** Open the **`Knowledge base & telemetry`** tab in Streamlit (or Swagger UI `POST /api/v1/kb/deploy`).
- **Action / Sample Input:** Trigger deployment of `datasets/policies/refund_policy_active.json` first outside the maintenance window (`simulate_window=false`), then run duplicate check and explain automated rollback on simulated health failure.
- **Spoken Script:**
  > "In the knowledge base management pipeline, our ingestion engine calculates SHA-256 hashes so only new or modified files are processed, while duplicate checksums are skipped automatically and malformed files move to quarantine. Approved updates pass pre-activation accuracy and grounding gates, deploy inside configured 2 AM to 4 AM maintenance windows, schedule retries at 15, 30, and 60 minutes on failure, and automatically roll back if 5-minute health checks degrade."

#### Scene 3: Multimodal OCR & Evidence Processing (1:15 – 1:55)
- **Visual:** Switch to the **`Multimodal OCR`** tab in Streamlit.
- **Sample Input:**
  - Upload file: `datasets/sample_invoices/invoice_valid_ORD99182.png`
  - Claim text: *"My invoice says Rs. 9999 for ORD-99182"*
  - Click **`Analyze document`**.
- **Expected Output:** Status shows `CONFLICT_DETECTED`, extracted evidence shows `order_id: "ORD-99182"`, `amount: 4999.0`, and the cross-check summary detects the mismatch (`customer stated 9999.0, but document shows 4999.0`) with PII masked.
- **Spoken Script:**
  > "In the Multimodal OCR tab, RapidOCR extracts Order IDs, dates, amounts, products, and error codes with zero hallucination—missing fields stay null. When I submit a conflicting payment claim against this synthetic invoice, `EvidenceValidator` catches the ₹4,999 versus ₹9,999 discrepancy and requests clarification. Blurry images, executables, hidden visual prompt injections are rejected, tasks exceeding 30 seconds move to a background queue, and uploaded files purge after 24 hours."

#### Scene 4: Automated Support Ticket Workflow (1:55 – 2:35)
- **Visual:** Switch to the **`Support tickets & SLA`** tab in Streamlit.
- **Action:** Click **`Convert active session to ticket`** (or display tickets auto-created from escalated sessions).
- **Expected Output:** Table displays `TICK-YYYYMMDD-...`, Priority (`P1`/`P2`/`P3`), Routed Team (`billing_support` / `on_call_queue`), and target SLA hours.
- **Spoken Script:**
  > "When an issue remains unresolved or requires specialist intervention, our ticketing workflow extracts customer, order, product, and contact details while prompting for missing mandatory fields. It scores priority from severity, sentiment, wait time, and customer impact, balances agent workloads by skill, and calculates SLA deadlines strictly excluding weekends and holidays, issuing warnings at 75% consumption and masking PII in handoff summaries."

#### Scene 5: RAG-Based Knowledge Assistant (2:35 – 3:15)
- **Visual:** Switch to the **`Assistant & sentiment`** tab in Streamlit.
- **Sample Inputs:**
  1. Click **`Refund policy (active)`** pill (with historical lookup OFF) $\rightarrow$ Returns active 2026 policy (`14 calendar days`) with expandable **`Source citations`** showing `refund_policy_active.json`.
  2. Toggle **`Enable historical policy lookup`** ON in the sidebar (`2024-06-15`) and ask *"What was the refund policy?"* $\rightarrow$ Resolves 2024 historical policy (`7 calendar days`).
  3. Click **`Test prompt injection`** $\rightarrow$ Rejected immediately by security guardrails.
- **Spoken Script:**
  > "Our RAG assistant enforces strict temporal and role-based filtering. Current queries return the active 2026 policy—ignoring expired 2024 and future 2027 drafts—with source citations attached to every answer. Toggling historical date lookup retrieves the exact policy active on June 15, 2024. Finally, prompt-injection attempts and unauthorized access to internal documents are blocked immediately."

#### Scene 6: Multilingual Sentiment, High-Risk Escalation & Sessions (3:15 – 4:00)
- **Visual:** Remain on **`Assistant & sentiment`** tab (set Role back to `customer`, historical toggle OFF).
- **Sample Input:** Click **`Hinglish high-risk payment`** pill (*"Mera payment do baar kat gaya ORD-99182 ke liye, please refund immediately!"*).
- **Expected Output:** Language detected as `HI`, `ORD-99182` preserved verbatim, high-risk duplicate payment rule triggers immediate `P1` escalation, auto-created ticket badge displays, and escalation notice appears.
- **Spoken Script:**
  > "The chatbot supports English, Spanish, French, and Hindi or Hinglish, including code-switching and typo normalization while keeping names, dates, and order IDs invariant. Notice how this Hinglish duplicate payment message preserves `ORD-99182`, triggers our high-risk escalation rule, routes to the on-call queue after hours, and automatically opens a P1 ticket. Sessions retain at least 10 messages, expire after 30 minutes idle, and restore masked summaries within 24 hours."

#### Scene 7: Automated Testing & Closing Summary (4:00 – 4:30)
- **Visual:** Switch to terminal and run:
  ```powershell
  python -m pytest tests/ -v
  ```
- **Expected Output:** `206 passed` across unit, end-to-end integration, and hidden evaluation stress suites.
- **Spoken Script:**
  > "All six subsystems, REST endpoints, security guardrails, and hidden evaluation edge cases are verified by 206 automated unit and integration tests passing 100%. All source code, synthetic datasets, documentation, and checklists are organized for final submission ahead of the December 16, 2026 deadline. Thank you for watching."
