"""Unified customer service orchestrator connecting all six modules end-to-end."""

from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path
import re
import time
import dateutil.parser
from typing import Any, Dict, List, Optional, Union
import logging

from sqlalchemy.orm import Session

from src.core.config import get_settings
from src.core.database import DocumentRecord, TicketRecord
from src.core.security import mask_sensitive_data, scan_prompt_injection
from src.modules.rag_engine.guardrails import REFUSAL_SECURITY_BLOCK
from src.core.telemetry import telemetry
from src.modules.conversation.models import ProcessedMessage, SessionResumeResult
from src.modules.conversation.session_manager import SessionManager
from src.modules.knowledge_base.release_manager import ReleaseManager, ReleaseResult
from src.modules.multimodal.extractor import EvidenceExtractor, ExtractedEvidence
from src.modules.multimodal.image_quality import ImageQualityInspector
from src.modules.multimodal.ocr_engine import OCREngine
from src.modules.multimodal.queue import BackgroundProcessingQueue, BackgroundTaskJob
from src.modules.multimodal.retention import FileRetentionManager, RetentionReport
from src.modules.multimodal.safety import MultimodalSafetyScanner, SafetyCheckResult
from src.modules.multimodal.validator import EvidenceValidator, ValidationResult
from src.modules.rag_engine.assistant import AssistantResponse, KnowledgeAssistant
from src.modules.rag_engine.chunker import TextChunker
from src.modules.rag_engine.document_loader import DocumentLoader
from src.modules.rag_engine.retriever import RAGRetriever
from src.modules.rag_engine.vector_store import VectorStore
from src.modules.sentiment.audit import EscalationAuditLogger
from src.modules.sentiment.classifier import MultilingualSentimentClassifier
from src.modules.sentiment.escalation import EscalationDecision, EscalationEngine
from src.modules.sentiment.history import SentimentHistoryTracker
from src.modules.sentiment.models import SentimentResult, SentimentType
from src.modules.sentiment.on_call import DispatchDecision, OnCallDispatcher
from src.modules.sentiment.tone_modulator import ToneModulator
from src.modules.ticketing.deduplication import DeduplicationResult, TicketDeduplicationManager
from src.modules.ticketing.generator import TicketGenerator
from src.modules.ticketing.models import ExtractedTicketData, TicketGenerationResult
from src.modules.ticketing.parser import ConversationTicketParser
from src.modules.ticketing.priority import PriorityAssessment, PriorityMatrix
from src.modules.ticketing.routing import RoutingResult, SkillWorkloadRouter, SupportAgent
from src.modules.ticketing.sla import BusinessCalendarSLAEngine, SLAStatus

logger = logging.getLogger(__name__)


@dataclass
class ChatTurnResult:
    """Comprehensive response payload for a single orchestrated customer interaction."""
    session_id: str
    customer_id: str
    session_status: str
    reply_text: str
    language: str
    is_code_switched: bool
    sentiment: str
    sentiment_confidence: float
    citations: List[Dict[str, Any]] = field(default_factory=list)
    rag_confidence: float = 0.0
    is_refusal: bool = False
    is_escalated: bool = False
    escalation_details: Optional[Dict[str, Any]] = None
    dispatch_details: Optional[Dict[str, Any]] = None
    ticket_created: Optional[Dict[str, Any]] = None
    evidence_validation: Optional[Dict[str, Any]] = None
    preserved_entities: Dict[str, str] = field(default_factory=dict)
    sub_requests_count: int = 0
    restored_summary: Optional[str] = None
    latency_seconds: float = 0.0

    def to_dict(self) -> Dict[str, Any]:
        """Serialize orchestrated chat turn to dictionary."""
        return {
            "session_id": self.session_id,
            "customer_id": self.customer_id,
            "session_status": self.session_status,
            "reply_text": self.reply_text,
            "language": self.language,
            "is_code_switched": self.is_code_switched,
            "sentiment": self.sentiment,
            "sentiment_confidence": round(self.sentiment_confidence, 4),
            "citations": self.citations,
            "rag_confidence": round(self.rag_confidence, 4),
            "is_refusal": self.is_refusal,
            "is_escalated": self.is_escalated,
            "escalation_details": self.escalation_details,
            "dispatch_details": self.dispatch_details,
            "ticket_created": self.ticket_created,
            "evidence_validation": self.evidence_validation,
            "preserved_entities": self.preserved_entities,
            "sub_requests_count": self.sub_requests_count,
            "restored_summary": self.restored_summary,
            "latency_seconds": round(self.latency_seconds, 4),
        }


@dataclass
class MultimodalUploadOutcome:
    """Result of scanning, OCR extraction, cross-validation, or queuing an uploaded artifact."""
    status: str  # "COMPLETED", "REJECTED_UNSAFE", "REUPLOAD_REQUIRED", "QUEUED_BACKGROUND", "CONFLICT_DETECTED"
    safety_result: SafetyCheckResult
    extracted_evidence: Optional[ExtractedEvidence] = None
    validation_result: Optional[ValidationResult] = None
    background_job: Optional[BackgroundTaskJob] = None
    message: str = ""

    def to_dict(self) -> Dict[str, Any]:
        return {
            "status": self.status,
            "is_safe": self.safety_result.is_safe,
            "rejection_reason": self.safety_result.rejection_reason,
            "extracted_evidence": self.extracted_evidence.to_dict() if self.extracted_evidence else None,
            "validation_result": self.validation_result.to_dict() if self.validation_result else None,
            "background_job": self.background_job.to_dict() if self.background_job else None,
            "message": self.message,
        }


class CustomerServiceOrchestrator:
    """Central integration engine wiring KB, Multimodal, Ticketing, RAG, Sentiment, and Multilingual Sessions."""

    def __init__(self, load_default_datasets: bool = True):
        self.settings = get_settings()
        self.settings.resolve_paths()

        # 1. RAG & Vector Store Foundation
        self.vector_store = VectorStore()
        self.retriever = RAGRetriever(vector_store=self.vector_store)
        self.assistant = KnowledgeAssistant(retriever=self.retriever)

        if load_default_datasets:
            self._bootstrap_default_knowledge_base()

        # 2. Knowledge Base Release Manager
        self.release_manager = ReleaseManager(vector_store=self.vector_store)

        # 3. Multimodal Engine
        self.safety_scanner = MultimodalSafetyScanner()
        self.ocr_engine = OCREngine()
        self.bg_queue = BackgroundProcessingQueue()
        self.retention_manager = FileRetentionManager()

        # 4. Ticketing, Routing & SLA Engine
        self.sla_engine = BusinessCalendarSLAEngine()
        self.router = SkillWorkloadRouter(agents=self._default_agents())

        # 5. Sentiment & Escalation Engine
        self.escalation_engine = EscalationEngine()
        self._session_sentiment_trackers: Dict[str, SentimentHistoryTracker] = {}
        self._first_negative_timestamps: Dict[str, datetime] = {}

        # 6. Multilingual & Session Lifecycle Manager
        self.session_manager = SessionManager()

    @staticmethod
    def _default_agents() -> List[SupportAgent]:
        return [
            SupportAgent("AGT-001", "Aarav Sharma", "billing_support", ["billing", "refund", "payment", "upi"]),
            SupportAgent("AGT-002", "Priya Nair", "technical_support", ["technical", "error", "503", "crash", "portal"]),
            SupportAgent("AGT-003", "Carlos Rivera", "accounts_support", ["account", "login", "password", "otp"]),
            SupportAgent("AGT-004", "Sophie Laurent", "academic_support", ["course", "content", "video", "assignment"]),
            SupportAgent("AGT-005", "Meera Patel", "operations_support", ["certificate", "internship", "lor"]),
            SupportAgent("AGT-006", "Rahul Verma", "general_support", ["general", "inquiry", "help"]),
        ]

    def _bootstrap_default_knowledge_base(self):
        """Load curated policies, FAQs, handbooks, and troubleshooting guides into the active VectorStore."""
        chunker = TextChunker(chunk_size=500, chunk_overlap=50)
        for sub in ["policies", "product_faqs", "documents", "troubleshooting_guides"]:
            target = self.settings.base_dir / "datasets" / sub
            if target.exists():
                try:
                    docs = DocumentLoader.load_directory(target)
                    if docs:
                        chunks = chunker.chunk_documents(docs)
                        self.vector_store.add_chunks(chunks)
                except Exception as ex:
                    logger.warning("Failed bootstrapping dataset dir %s: %s", target, ex)

    @staticmethod
    def _detect_historical_date_from_query(message: str) -> Optional[datetime]:
        """Extract an explicit past date when the customer asks a historical policy question."""
        if not message:
            return None
        lower_msg = message.lower()
        historical_cues = ("was", "were", "historical", "previously", "back in", "older policy", "earlier policy")
        has_cue = any(re.search(r"\b" + re.escape(c) + r"\b", lower_msg) for c in historical_cues)

        # Match YYYY-MM-DD or Month DD, YYYY
        iso_match = re.search(r"\b(20\d{2}-\d{2}-\d{2})\b", message)
        if iso_match:
            try:
                parsed = dateutil.parser.isoparse(iso_match.group(1)).replace(tzinfo=timezone.utc)
                if has_cue or parsed.year < datetime.now(timezone.utc).year:
                    return parsed
            except Exception:
                pass

        month_match = re.search(
            r"\b((?:Jan|Feb|Mar|Apr|May|Jun|Jul|Aug|Sep|Oct|Nov|Dec)[a-z]*\s+\d{1,2},?\s+20\d{2})\b",
            message,
            re.IGNORECASE,
        )
        if month_match:
            try:
                parsed = dateutil.parser.parse(month_match.group(1)).replace(tzinfo=timezone.utc)
                if has_cue or parsed.year < datetime.now(timezone.utc).year:
                    return parsed
            except Exception:
                pass

        year_match = re.search(r"\b(?:in|during|for)\s+(20\d{2})\b", lower_msg)
        if year_match and has_cue:
            yr = int(year_match.group(1))
            if yr < datetime.now(timezone.utc).year:
                return datetime(yr, 6, 15, tzinfo=timezone.utc)

        return None

    def handle_chat_message(
        self,
        customer_id: str,
        message: str,
        db_session: Optional[Session] = None,
        user_role: str = "customer",
        target_date: Optional[datetime] = None,
        is_historical: bool = False,
        current_time: Optional[datetime] = None,
        attachment_path: Optional[Union[str, Path]] = None,
        auto_escalate_ticket: bool = True,
    ) -> ChatTurnResult:
        """Execute a complete multi-module customer service turn."""
        start_perf = time.perf_counter()
        now = current_time or datetime.now(timezone.utc)

        # 1. Start or Resume Isolated Session
        resume_res: SessionResumeResult = self.session_manager.start_or_resume_session(
            customer_id=customer_id,
            current_time=now,
            db_session=db_session,
        )
        sid = resume_res.session.session_id

        # 1b. Early Prompt-Injection Defense (before escalation/ticket creation or RAG execution)
        is_attack, attack_reason = scan_prompt_injection(message)
        if is_attack:
            if db_session is not None:
                telemetry.log_audit_event(
                    db=db_session,
                    event_type="PROMPT_INJECTION_BLOCKED",
                    severity="warning",
                    details={"customer_id": customer_id, "session_id": sid, "reason": attack_reason},
                )
            elapsed = time.perf_counter() - start_perf
            telemetry.record_request(latency_seconds=elapsed, is_failure=True, confidence=0.0)
            return ChatTurnResult(
                session_id=sid,
                customer_id=customer_id,
                session_status=resume_res.session_status if hasattr(resume_res, "session_status") else resume_res.status,
                reply_text=REFUSAL_SECURITY_BLOCK,
                language=resume_res.session.language or "en",
                is_code_switched=False,
                sentiment="neutral",
                sentiment_confidence=1.0,
                rag_confidence=0.0,
                is_refusal=True,
                is_escalated=False,
                escalation_details={"is_escalated": False, "blocked_by_security": True},
                preserved_entities=dict(resume_res.session.tracked_entities),
                latency_seconds=round(elapsed, 4),
            )

        # Initialize per-session sentiment history if needed
        if sid not in self._session_sentiment_trackers:
            self._session_sentiment_trackers[sid] = SentimentHistoryTracker()
        sent_tracker = self._session_sentiment_trackers[sid]

        # 2. Process Multilingual Input, Code-Switching, Normalization & Context Window
        processed: ProcessedMessage = self.session_manager.process_turn(
            session_id=sid,
            user_message=message,
            current_time=now,
            db_session=db_session,
        )

        # 3. Sentiment Classification & Trajectory Tracking
        sent_result: SentimentResult = sent_tracker.add_message(message)
        if sent_result.sentiment in {SentimentType.NEGATIVE, SentimentType.FRUSTRATED, SentimentType.SARCASTIC}:
            self._first_negative_timestamps.setdefault(sid, now)

        # 4. Escalation & On-Call Evaluation
        escalation_decision: EscalationDecision = self.escalation_engine.evaluate_escalation(
            latest_message=message,
            history_tracker=sent_tracker,
            first_negative_timestamp=self._first_negative_timestamps.get(sid),
            current_time=now,
            session_id=sid,
        )

        dispatch_decision: Optional[DispatchDecision] = None
        created_ticket_dict: Optional[Dict[str, Any]] = None

        if escalation_decision.is_escalated:
            dispatch_decision = OnCallDispatcher.dispatch_escalation(
                escalation=escalation_decision,
                current_time=now,
            )
            if db_session is not None:
                EscalationAuditLogger.log_escalation(
                    db_session=db_session,
                    escalation=escalation_decision,
                    dispatch=dispatch_decision,
                )
            if auto_escalate_ticket:
                ticket_res = self.create_ticket_from_session(
                    session_id=sid,
                    db_session=db_session,
                    severity="critical" if escalation_decision.priority == "P1" else "high",
                    is_high_risk=(escalation_decision.activated_condition == "HIGH_RISK_DETECTED"),
                    current_time=now,
                )
                created_ticket_dict = ticket_res

        # 5. Optional Multimodal Attachment Processing
        evidence_validation_dict: Optional[Dict[str, Any]] = None
        attachment_note = ""
        if attachment_path:
            upload_res = self.process_multimodal_upload(
                file_path=attachment_path,
                customer_message=message,
            )
            evidence_validation_dict = upload_res.to_dict()
            if upload_res.status != "COMPLETED":
                attachment_note = f"\n\n[Attachment Check] {upload_res.message}"

        # 6. Low-Confidence Input Clarification Check
        if processed.is_low_confidence and processed.clarification_prompt and not escalation_decision.is_escalated:
            reply_text = processed.clarification_prompt + attachment_note
            self.session_manager.record_assistant_reply(
                session_id=sid,
                reply_text=reply_text,
                language=processed.language,
                current_time=now,
                db_session=db_session,
            )
            elapsed = time.perf_counter() - start_perf
            telemetry.record_request(latency_seconds=elapsed, is_failure=False, confidence=0.5)
            return ChatTurnResult(
                session_id=sid,
                customer_id=customer_id,
                session_status=resume_res.status,
                reply_text=reply_text,
                language=processed.language,
                is_code_switched=processed.is_code_switched,
                sentiment=sent_result.sentiment.value,
                sentiment_confidence=sent_result.confidence,
                preserved_entities=dict(resume_res.session.tracked_entities),
                sub_requests_count=len(processed.sub_requests),
                restored_summary=resume_res.restored_summary,
                evidence_validation=evidence_validation_dict,
                latency_seconds=round(elapsed, 4),
            )

        # 7. Grounded RAG Answer with Temporal & RBAC Filtering
        eff_is_historical = is_historical
        eff_target_date = target_date
        if not eff_is_historical and eff_target_date is None:
            detected_hist_dt = self._detect_historical_date_from_query(message)
            if detected_hist_dt is not None:
                eff_is_historical = True
                eff_target_date = detected_hist_dt

        rag_query = processed.normalized_text or message
        rag_res: AssistantResponse = self.assistant.answer_question(
            query=rag_query,
            user_role=user_role,
            target_date=eff_target_date,
            is_historical=eff_is_historical,
        )

        # 8. Policy-Safe Tone Modulation
        if rag_res.is_refusal:
            core_reply = rag_res.answer
        else:
            core_reply = ToneModulator.modulate_response(
                base_response=rag_res.answer,
                sentiment_input=sent_tracker.get_state(),
                language=processed.language,
            )

        if escalation_decision.is_escalated and dispatch_decision is not None:
            core_reply = f"{core_reply}\n\n[Escalation Notice] {dispatch_decision.customer_notification}"
            if created_ticket_dict and created_ticket_dict.get("ticket_number"):
                core_reply += f" Support Ticket: {created_ticket_dict['ticket_number']}."

        if attachment_note:
            core_reply += attachment_note

        # Record assistant message in isolated context
        self.session_manager.record_assistant_reply(
            session_id=sid,
            reply_text=core_reply,
            language=processed.language,
            current_time=now,
            db_session=db_session,
        )

        elapsed = time.perf_counter() - start_perf
        telemetry.record_request(
            latency_seconds=elapsed,
            is_failure=bool(rag_res.is_refusal and "SECURITY" in (rag_res.refusal_reason or "")),
            confidence=rag_res.confidence_score,
            is_escalation=escalation_decision.is_escalated,
        )

        citations_list = [
            {
                "doc_id": c.doc_id,
                "source_file": c.source_file,
                "version": c.version,
                "title": c.title,
                "access_level": c.access_level,
                "snippet": c.snippet,
            }
            for c in rag_res.citations
        ]

        return ChatTurnResult(
            session_id=sid,
            customer_id=customer_id,
            session_status=resume_res.status,
            reply_text=core_reply,
            language=processed.language,
            is_code_switched=processed.is_code_switched,
            sentiment=sent_result.sentiment.value,
            sentiment_confidence=sent_result.confidence,
            citations=citations_list,
            rag_confidence=rag_res.confidence_score,
            is_refusal=rag_res.is_refusal,
            is_escalated=escalation_decision.is_escalated,
            escalation_details=escalation_decision.to_dict() if escalation_decision.is_escalated else None,
            dispatch_details=dispatch_decision.to_dict() if dispatch_decision else None,
            ticket_created=created_ticket_dict,
            evidence_validation=evidence_validation_dict,
            preserved_entities=dict(resume_res.session.tracked_entities),
            sub_requests_count=len(processed.sub_requests),
            restored_summary=resume_res.restored_summary,
            latency_seconds=round(elapsed, 4),
        )

    def process_multimodal_upload(
        self,
        file_path: Union[str, Path],
        customer_message: str = "",
        customer_id: Optional[str] = None,
        timeout_seconds: Optional[float] = None,
        simulate_slow_seconds: float = 0.0,
    ) -> MultimodalUploadOutcome:
        """Scan file safety, run OCR & quality checks (with 30s background fallback), and cross-check evidence."""
        path = Path(file_path)

        # 1. File Safety Check
        file_safety = self.safety_scanner.scan_file(path)
        if not file_safety.is_safe:
            return MultimodalUploadOutcome(
                status="REJECTED_UNSAFE",
                safety_result=file_safety,
                message=file_safety.rejection_reason or "File failed safety verification.",
            )

        # 1b. Image Quality Check for image files
        is_low_quality = False
        quality_warning: Optional[str] = None
        if path.suffix.lower() in OCREngine.IMAGE_EXTENSIONS:
            q_assessment = ImageQualityInspector.assess_image(path)
            if q_assessment.is_low_quality:
                is_low_quality = True
                quality_warning = q_assessment.clarification_message or q_assessment.rejection_reason

        # 2. OCR Extraction via 30-second SLA Queue
        def _run_ocr():
            if simulate_slow_seconds > 0:
                time.sleep(simulate_slow_seconds)
            return self.ocr_engine.extract_text(path)

        ocr_res, job = self.bg_queue.submit_and_wait(
            _run_ocr,
            customer_id=customer_id,
            file_path=path,
            timeout_seconds=timeout_seconds,
        )

        if ocr_res is None:
            return MultimodalUploadOutcome(
                status="QUEUED_BACKGROUND",
                safety_result=file_safety,
                background_job=job,
                message=job.notification_message or "Task queued for background processing.",
            )

        # 3. Scan OCR Extracted Text for Visual Prompt Injections
        text_safety = self.safety_scanner.scan_extracted_text(ocr_res.text)
        if not text_safety.is_safe:
            return MultimodalUploadOutcome(
                status="REJECTED_UNSAFE",
                safety_result=text_safety,
                message=text_safety.rejection_reason or "Hidden malicious instruction rejected.",
            )

        # 4. Zero-Hallucination Entity Extraction
        evidence = EvidenceExtractor.extract_from_text(
            text=ocr_res.text,
            confidence=ocr_res.confidence,
            is_low_quality=is_low_quality,
            quality_warning=quality_warning,
        )

        if evidence.is_low_quality:
            return MultimodalUploadOutcome(
                status="REUPLOAD_REQUIRED",
                safety_result=file_safety,
                extracted_evidence=evidence,
                message=evidence.quality_warning or "Image is too blurry or low-resolution; please re-upload.",
            )

        # 5. Cross-Validate with Customer Claim if message provided
        if customer_message.strip():
            val_res = EvidenceValidator.validate_and_cross_check(
                customer_message=customer_message,
                image_evidence=evidence,
            )
            if val_res.has_conflict:
                return MultimodalUploadOutcome(
                    status="CONFLICT_DETECTED",
                    safety_result=file_safety,
                    extracted_evidence=evidence,
                    validation_result=val_res,
                    message=val_res.clarification_prompt or "Discrepancy detected between message and document.",
                )
            return MultimodalUploadOutcome(
                status="COMPLETED",
                safety_result=file_safety,
                extracted_evidence=evidence,
                validation_result=val_res,
                message="Document processed and cross-validated successfully.",
            )

        return MultimodalUploadOutcome(
            status="COMPLETED",
            safety_result=file_safety,
            extracted_evidence=evidence,
            message="OCR extraction completed cleanly.",
        )

    def create_ticket_from_session(
        self,
        session_id: str,
        db_session: Optional[Session] = None,
        customer_impact: str = "individual",
        severity: Optional[str] = None,
        is_high_risk: bool = False,
        current_time: Optional[datetime] = None,
        force_defaults: bool = False,
    ) -> Dict[str, Any]:
        """Convert an active or unresolved session into a prioritized, routed, SLA-tracked support ticket."""
        now = current_time or datetime.now(timezone.utc)
        session = self.session_manager.get_session(session_id)
        if session is None:
            return {"status": "FAILED", "error": f"Session '{session_id}' not found."}

        transcript = [{"role": m.role, "content": m.content} for m in session.messages]
        extracted: ExtractedTicketData = ConversationTicketParser.parse_conversation(transcript)

        # Merge entities already tracked in session context
        entities = session.tracked_entities
        if not extracted.customer_name and entities.get("customer_name"):
            extracted.customer_name = entities["customer_name"]
        if not extracted.customer_email and entities.get("customer_email"):
            extracted.customer_email = entities["customer_email"]
        if not extracted.customer_phone and entities.get("customer_phone"):
            extracted.customer_phone = entities["customer_phone"]
        if not extracted.order_id and entities.get("order_id"):
            extracted.order_id = entities["order_id"]
        if not extracted.product_name and entities.get("product_name"):
            extracted.product_name = entities["product_name"]

        # When auto-escalating an urgent risk, populate fallback contact from customer_id if missing
        if force_defaults or is_high_risk:
            if not extracted.customer_name:
                extracted.customer_name = session.customer_id or "Customer"
            if not extracted.customer_email and not extracted.customer_phone:
                extracted.customer_email = f"{session.customer_id}@customer.local"
            if not extracted.order_id and not extracted.product_name:
                extracted.product_name = "General Support"
            if not extracted.issue_summary:
                extracted.issue_summary = "Escalated high-risk customer inquiry."
            extracted.missing_mandatory_fields = []
            extracted.is_complete = True

        # Re-evaluate completeness after session entity merge
        if not force_defaults and not is_high_risk:
            missing = []
            if not extracted.customer_name:
                missing.append("customer_name")
            if not extracted.customer_email and not extracted.customer_phone:
                missing.append("contact_details")
            if not extracted.issue_summary:
                missing.append("issue_summary")
            if not extracted.order_id and not extracted.product_name:
                missing.append("order_or_product")
            extracted.missing_mandatory_fields = missing
            extracted.is_complete = len(missing) == 0

        if not extracted.is_complete:
            return {
                "status": "PENDING_CUSTOMER_INFO",
                "missing_fields": extracted.missing_mandatory_fields,
                "clarification_prompt": extracted.clarification_prompt,
            }

        # Check deduplication against open tickets in DB
        dedup_res: Optional[DeduplicationResult] = None
        if db_session is not None:
            open_tickets = db_session.query(TicketRecord).all()
            dedup_res = TicketDeduplicationManager.analyze_and_group(extracted, open_tickets)
            if dedup_res.is_duplicate:
                return {
                    "status": "DUPLICATE_MERGED",
                    "matched_ticket_number": dedup_res.matched_ticket_number,
                    "summary_note": dedup_res.summary_note,
                    "handoff_summary": dedup_res.masked_handoff_summary,
                }

        # Sentiment state for priority scoring
        sent_tracker = self._session_sentiment_trackers.get(session_id)
        current_sent = sent_tracker.get_state().current_sentiment.value if sent_tracker else "neutral"

        # Calculate Priority & SLA Hours
        prio: PriorityAssessment = PriorityMatrix.calculate_priority(
            category=extracted.issue_category,
            severity=severity,
            sentiment=current_sent,
            customer_impact=customer_impact,
            is_high_risk=is_high_risk,
        )

        # Skill & Workload Routing
        routing: RoutingResult = self.router.route_ticket(
            category=extracted.issue_category,
            priority=prio.priority,
            submission_time=now.replace(tzinfo=None) if now.tzinfo else now,
        )

        # SLA Deadline calculation (naive local/business calendar datetime)
        calc_now = now.replace(tzinfo=None) if now.tzinfo else now
        sla_deadline = self.sla_engine.calculate_deadline(calc_now, prio.sla_hours)

        # Persist ticket via TicketGenerator
        gen_res: TicketGenerationResult = TicketGenerator.generate_ticket(
            ticket_data=extracted,
            db_session=db_session,
            session_id=session_id,
            initial_priority=prio.priority,
        )

        # Enrich persisted DB ticket with routing & SLA fields
        if db_session is not None and gen_res.ticket_id:
            rec = db_session.query(TicketRecord).filter_by(id=gen_res.ticket_id).first()
            if rec:
                rec.assigned_agent_id = routing.assigned_agent_id
                rec.routed_team = routing.routed_team
                rec.sla_hours = prio.sla_hours
                rec.sla_deadline = sla_deadline
                db_session.commit()

        return {
            "status": gen_res.status,
            "ticket_id": gen_res.ticket_id,
            "ticket_number": gen_res.ticket_number,
            "priority": prio.priority,
            "sla_hours": prio.sla_hours,
            "sla_deadline": sla_deadline.isoformat(),
            "routed_team": routing.routed_team,
            "assigned_agent": routing.assigned_agent_name,
            "routing_status": routing.status,
            "deduplication_action": dedup_res.action if dedup_res else "CREATE_NEW",
            "handoff_summary": gen_res.handoff_summary,
        }

    def deploy_kb_document(
        self,
        file_path: Union[str, Path],
        db_session: Session,
        simulate_window: bool = False,
        simulate_unhealthy: bool = False,
    ) -> ReleaseResult:
        """Execute Knowledge Base update lifecycle with quality gate and rollback."""
        return self.release_manager.deploy_document_update(
            file_path=Path(file_path),
            db=db_session,
            simulate_window=simulate_window,
            simulate_unhealthy=simulate_unhealthy,
        )

    def purge_expired_uploads(self) -> RetentionReport:
        """Delete expired customer uploaded files per retention policy."""
        return self.retention_manager.purge_expired_files()
