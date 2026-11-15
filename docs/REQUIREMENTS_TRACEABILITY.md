# Requirements Traceability Matrix & 20-Day Roadmap

This document maps every requirement across the 6 internship assignments to specific technical modules, database entities, testing targets, and execution days.

---

## 1. Traceability Matrix

| Requirement ID | Module / Task | Description | Architecture Component | Target Roadmap Day | Verification Target |
| :--- | :--- | :--- | :--- | :--- | :--- |
| **REQ-T1-01** | Task 1: KB Pipeline | Process only new or modified documents | `src/modules/knowledge_base/` | Day 6 | Hash change detection test |
| **REQ-T1-02** | Task 1: KB Pipeline | Detect and ignore duplicate documents | `src/modules/knowledge_base/` | Day 6 | Duplicate ingest rejection test |
| **REQ-T1-03** | Task 1: KB Pipeline | Validate files & quarantine corrupt/invalid | `src/modules/knowledge_base/` | Day 6 | Quarantine isolation test |
| **REQ-T1-04** | Task 1: KB Pipeline | Maintain versioning & instant rollback | `src/core/database.py`, `src/modules/knowledge_base/` | Day 6, Day 7 | Atomic rollback test |
| **REQ-T1-05** | Task 1: KB Pipeline | Pre-activation quality & grounding gate | `src/modules/knowledge_base/evaluator.py` | Day 7 | Quality rejection test |
| **REQ-T1-06** | Task 1: KB Pipeline | Scheduled updates with 15, 30, 60m retries | `src/modules/knowledge_base/scheduler.py` | Day 7 | Exponential backoff retry test |
| **REQ-T1-07** | Task 1: KB Pipeline | Maintenance window activation only | `src/core/config.py`, `src/modules/knowledge_base/` | Day 7 | Out-of-window block test |
| **REQ-T1-08** | Task 1: KB Pipeline | 5-minute health check with auto-rollback | `src/modules/knowledge_base/health.py` | Day 7 | Synthetic health check rollback test |
| **REQ-T1-09** | Task 1: KB Pipeline | Access control, injection defense, masking | `src/core/security.py` | Day 5, Day 7 | Prompt injection & PII mask test |
| **REQ-T1-10** | Task 1: KB Pipeline | Monitoring: latency, failures, confidence | `src/core/telemetry.py` | Day 7, Day 16 | Telemetry log & counter test |
| **REQ-T2-01** | Task 2: Multimodal | OCR on invoices, PDFs, screenshots, images | `src/modules/multimodal/ocr.py` | Day 8 | RapidOCR extraction test |
| **REQ-T2-02** | Task 2: Multimodal | Extract order ID, date, amount, SKU, errors | `src/modules/multimodal/extractor.py` | Day 8 | Entity extraction accuracy test |
| **REQ-T2-03** | Task 2: Multimodal | Cross-check OCR evidence vs user claims | `src/modules/multimodal/validator.py` | Day 9 | Discrepancy detection test |
| **REQ-T2-04** | Task 2: Multimodal | Request clarification on conflict/low quality | `src/modules/multimodal/validator.py` | Day 9 | Low-quality image re-request test |
| **REQ-T2-05** | Task 2: Multimodal | Never invent/hallucinate missing values | `src/modules/multimodal/extractor.py` | Day 8, Day 9 | Hallucination prevention test |
| **REQ-T2-06** | Task 2: Multimodal | Mask personal & payment info in logs | `src/core/security.py` | Day 9 | Log scrubber verification |
| **REQ-T2-07** | Task 2: Multimodal | Reject unsafe files & hidden visual prompts | `src/modules/multimodal/safety.py` | Day 9 | Visual prompt injection test |
| **REQ-T2-08** | Task 2: Multimodal | Move processing >30s to background queue | `src/modules/multimodal/queue.py` | Day 9 | Async timeout & notification test |
| **REQ-T2-09** | Task 2: Multimodal | Delete uploaded files after retention window | `src/modules/multimodal/retention.py` | Day 9 | Retention expiration purge test |
| **REQ-T3-01** | Task 3: Ticketing | Extract customer, order, product, issue, contact| `src/modules/ticketing/parser.py` | Day 10 | Entity extraction & request loop test |
| **REQ-T3-02** | Task 3: Ticketing | Calculate priority (severity, sentiment, SLA) | `src/modules/ticketing/priority.py` | Day 11 | Priority matrix score test |
| **REQ-T3-03** | Task 3: Ticketing | Route tickets by skills, load, business hours | `src/modules/ticketing/router.py` | Day 11 | Skill & workload dispatch test |
| **REQ-T3-04** | Task 3: Ticketing | SLA calculator excluding weekends & holidays | `src/modules/ticketing/sla.py` | Day 11 | Business calendar exclusion test |
| **REQ-T3-05** | Task 3: Ticketing | 75% SLA warning & automatic breach escalate | `src/modules/ticketing/sla.py` | Day 11 | SLA warning & escalation test |
| **REQ-T3-06** | Task 3: Ticketing | Detect duplicates, group related, split unrelated | `src/modules/ticketing/clustering.py` | Day 11 | Duplicate detection & grouping test |
| **REQ-T3-07** | Task 3: Ticketing | Generate masked handoff summary | `src/modules/ticketing/handoff.py` | Day 11 | Sanitized handoff summary test |
| **REQ-T4-01** | Task 4: RAG Engine | Rich metadata (version, product, region, dates)| `src/modules/rag_engine/schema.py` | Day 4 | Metadata indexing test |
| **REQ-T4-02** | Task 4: RAG Engine | Role-based authorized access retrieval | `src/modules/rag_engine/retriever.py` | Day 5 | RBAC partition filtering test |
| **REQ-T4-03** | Task 4: RAG Engine | Select latest applicable policy on conflict | `src/modules/rag_engine/resolver.py` | Day 4, Day 5 | Policy version precedence test |
| **REQ-T4-04** | Task 4: RAG Engine | Temporal filtering (current vs historical) | `src/modules/rag_engine/temporal.py` | Day 4, Day 5 | Historical policy query test |
| **REQ-T4-05** | Task 4: RAG Engine | Source citations with every factual statement | `src/modules/rag_engine/citation.py` | Day 5 | Citation attachment test |
| **REQ-T4-06** | Task 4: RAG Engine | Refuse/clarify when missing or ambiguous | `src/modules/rag_engine/guardrails.py` | Day 5 | Refusal on out-of-scope query test |
| **REQ-T4-07** | Task 4: RAG Engine | Detect unsupported claims & ignore injection | `src/modules/rag_engine/guardrails.py` | Day 5 | Grounding check & injection block test |
| **REQ-T5-01** | Task 5: Sentiment | 6-class sentiment classification | `src/modules/sentiment/classifier.py` | Day 12 | Sentiment precision test |
| **REQ-T5-02** | Task 5: Sentiment | Conversation history analysis + confidence | `src/modules/sentiment/classifier.py` | Day 12 | Multi-turn sentiment score test |
| **REQ-T5-03** | Task 5: Sentiment | Tone adaptation without policy modification | `src/modules/sentiment/tone.py` | Day 12 | Empathy modulation test |
| **REQ-T5-04** | Task 5: Sentiment | Escalate repeated negative messages | `src/modules/sentiment/escalation.py` | Day 13 | Consecutive negative escalation test |
| **REQ-T5-05** | Task 5: Sentiment | Detect high-risk: compromise, double charge, legal| `src/modules/sentiment/risk.py` | Day 13 | High-risk phrase trigger test |
| **REQ-T5-06** | Task 5: Sentiment | After-hours on-call queue vs next-day queue | `src/modules/sentiment/escalation.py` | Day 13 | After-hours routing test |
| **REQ-T5-07** | Task 5: Sentiment | Auto-escalate negative unresolved >15 min | `src/modules/sentiment/escalation.py` | Day 13 | Stagnant conversation escalate test |
| **REQ-T5-08** | Task 5: Sentiment | Record escalation audit: reason, rule, summary| `src/core/database.py`, `src/modules/sentiment/`| Day 13 | Audit log record test |
| **REQ-T6-01** | Task 6: Multilingual| Support 3 additional languages (ES, FR, HI) | `src/modules/conversation/language.py` | Day 14 | Multilingual detection & reply test |
| **REQ-T6-02** | Task 6: Multilingual| Handle code-switching & dynamic switching | `src/modules/conversation/language.py` | Day 14 | Code-switching continuity test |
| **REQ-T6-03** | Task 6: Multilingual| Preserve names, orders, dates, SKUs verbatim | `src/modules/conversation/entities.py` | Day 14 | Entity invariance test |
| **REQ-T6-04** | Task 6: Multilingual| Context retention for >=10 messages | `src/modules/conversation/context.py` | Day 15 | 10-turn memory retention test |
| **REQ-T6-05** | Task 6: Multilingual| Isolate simultaneous customer sessions | `src/modules/conversation/session.py` | Day 15 | Concurrent session isolation test |
| **REQ-T6-06** | Task 6: Multilingual| Clarification on low language/intent score | `src/modules/conversation/dialogue.py` | Day 14, Day 15 | Disambiguation prompt test |
| **REQ-T6-07** | Task 6: Multilingual| Typo, transliteration, multi-request, corrections| `src/modules/conversation/dialogue.py` | Day 14, Day 15 | Transliteration & correction test |
| **REQ-T6-08** | Task 6: Multilingual| 30m inactivity timeout & 24h summary recovery | `src/modules/conversation/session.py` | Day 15 | Session timeout & restore test |
| **REQ-T6-09** | Task 6: Multilingual| Configurable languages, thresholds, timings | `src/core/config.py` | Day 1, Day 15 | Runtime dynamic config test |

---

## 2. 20-Day Execution Roadmap Summary

- **Day 1**: Existing repository inspection, requirements analysis, project architecture understanding, security fixes, and foundation setup.
- **Day 2**: Development environment analysis, dependency verification, and implementation planning.
- **Day 3**: RAG document loading, text extraction, chunking, and embeddings.
- **Day 4**: Vector database integration, document metadata, and similarity retrieval.
- **Day 5**: Source citations, policy filtering, access control, and prompt-injection protection.
- **Day 6**: Knowledge base document validation, duplicate detection, versioning, and quarantine.
- **Day 7**: Scheduled updates, retries, maintenance windows, quality gates, and rollback.
- **Day 8**: OCR implementation and PDF, screenshot, invoice, and image processing.
- **Day 9**: Evidence validation, sensitive-data masking, unsafe file detection, and retention.
- **Day 10**: Structured support ticket generation and customer information extraction.
- **Day 11**: Ticket prioritisation, agent routing, duplicate detection, and SLA management.
- **Day 12**: Sentiment classification and confidence scoring.
- **Day 13**: High-risk complaint detection, escalation, and after-hours handling.
- **Day 14**: Three additional languages, language detection, and switching.
- **Day 15**: Conversation context, session isolation, timeout, and session restoration.
- **Day 16**: Integration of all six modules.
- **Day 17**: Security, privacy, validation, and error-handling improvements.
- **Day 18**: Functional testing, integration testing, and edge-case testing.
- **Day 19**: Bug fixing, performance optimisation, and requirement verification.
- **Day 20**: Final quality checks, README, documentation, evidence, and internship report.
