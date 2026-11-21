"""End-to-end RAG knowledge assistant with source citations, temporal filtering, and guardrails."""

from dataclasses import dataclass, field
from datetime import datetime, timezone
import time
from typing import Any, Dict, List, Optional

from src.core.security import mask_sensitive_data
from src.core.telemetry import telemetry
from src.modules.rag_engine.citation import Citation, CitationEngine
from src.modules.rag_engine.guardrails import (
    EvidenceGuardrail,
    PromptInjectionGuardrail,
    REFUSAL_AMBIGUOUS_EVIDENCE,
    REFUSAL_INSUFFICIENT_EVIDENCE,
    REFUSAL_SECURITY_BLOCK,
)
from src.modules.rag_engine.retriever import (
    RAGRetriever,
    RetrievalFilter,
    SearchResult,
)


@dataclass
class AssistantResponse:
    """Standardized response from the Knowledge Assistant."""
    answer: str
    citations: List[Citation] = field(default_factory=list)
    is_refusal: bool = False
    refusal_reason: Optional[str] = None
    confidence_score: float = 0.0
    retrieved_sources: List[str] = field(default_factory=list)
    latency_seconds: float = 0.0


class KnowledgeAssistant:
    """Enterprise RAG assistant orchestrating retrieval, safety guardrails, citations, and grounding."""

    def __init__(
        self,
        retriever: RAGRetriever,
        min_confidence: float = 0.15,
    ):
        self.retriever = retriever
        self.min_confidence = min_confidence

    def answer_question(
        self,
        query: str,
        user_role: str = "customer",
        target_date: Optional[datetime] = None,
        is_historical: bool = False,
        product: Optional[str] = None,
        region: Optional[str] = None,
    ) -> AssistantResponse:
        """Process user query with full safety checks, temporal retrieval, and citations."""
        start_time = time.perf_counter()

        # Step 1: Pre-retrieval Prompt Injection Scan
        is_attack, attack_reason = PromptInjectionGuardrail.inspect_query(query)
        if is_attack:
            elapsed = time.perf_counter() - start_time
            telemetry.record_request(latency_seconds=elapsed, is_failure=True, confidence=0.0)
            return AssistantResponse(
                answer=REFUSAL_SECURITY_BLOCK,
                citations=[],
                is_refusal=True,
                refusal_reason=f"SECURITY_VIOLATION: {attack_reason}",
                confidence_score=0.0,
                retrieved_sources=[],
                latency_seconds=round(elapsed, 4),
            )

        # Step 2: Temporal & Access-Controlled Retrieval
        retrieval_filter = RetrievalFilter(
            user_role=user_role,
            target_date=target_date,
            is_historical=is_historical,
            product=product,
            region=region,
        )
        search_results = self.retriever.retrieve(
            query=query,
            top_k=3,
            min_score=self.min_confidence,
            filters=retrieval_filter,
        )

        # Step 3: Evidence Guardrail Check
        is_sufficient, reason = EvidenceGuardrail.check_sufficiency(
            search_results=search_results,
            query=query,
            min_confidence=self.min_confidence,
        )
        if not is_sufficient:
            elapsed = time.perf_counter() - start_time
            telemetry.record_request(latency_seconds=elapsed, is_failure=False, confidence=0.0)
            refusal_text = (
                REFUSAL_AMBIGUOUS_EVIDENCE
                if reason == "AMBIGUOUS_EVIDENCE"
                else REFUSAL_INSUFFICIENT_EVIDENCE
            )
            return AssistantResponse(
                answer=refusal_text,
                citations=[],
                is_refusal=True,
                refusal_reason=reason,
                confidence_score=0.0,
                retrieved_sources=[],
                latency_seconds=round(elapsed, 4),
            )

        # Step 4: Neutralize Document-Embedded Instructions & Build Citations
        sanitized_chunks: List[str] = []
        for res in search_results:
            clean_text, _ = PromptInjectionGuardrail.sanitize_document_content(res.text)
            sanitized_chunks.append(clean_text)

        citations = CitationEngine.build_citations(search_results)
        citations_footer = CitationEngine.format_citations_footer(citations)

        # Step 5: Synthesize Grounded Answer
        # Combine unique retrieved contexts for comprehensive grounded answer
        unique_chunks: List[str] = []
        for ch in sanitized_chunks:
            s_ch = ch.strip()
            if s_ch and s_ch not in unique_chunks:
                unique_chunks.append(s_ch)

        answer_body = "\n\n".join(unique_chunks)
        full_answer = f"{answer_body}{citations_footer}"

        # Mask sensitive data in output
        safe_answer = mask_sensitive_data(full_answer)

        # Verify Grounding
        grounding_score, unsupported = CitationEngine.verify_grounding(
            answer=answer_body,
            retrieved_contexts=sanitized_chunks,
        )

        elapsed = time.perf_counter() - start_time
        telemetry.record_request(
            latency_seconds=elapsed,
            is_failure=False,
            confidence=grounding_score,
        )

        return AssistantResponse(
            answer=safe_answer,
            citations=citations,
            is_refusal=False,
            refusal_reason=None,
            confidence_score=grounding_score,
            retrieved_sources=[c.source_file for c in citations],
            latency_seconds=round(elapsed, 4),
        )
