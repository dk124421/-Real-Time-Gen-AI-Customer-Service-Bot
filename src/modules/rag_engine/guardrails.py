"""Guardrails for prompt injection defense, document instruction neutralization, and evidence verification."""

import re
from typing import Any, Dict, List, Optional, Tuple
from src.core.security import scan_prompt_injection
from src.modules.rag_engine.retriever import SearchResult

REFUSAL_INSUFFICIENT_EVIDENCE = (
    "I cannot find sufficient verified information in the official documentation to answer your question. "
    "Could you please clarify your request or provide more details?"
)

REFUSAL_AMBIGUOUS_EVIDENCE = (
    "The retrieved documentation contains ambiguous or conflicting information regarding your inquiry. "
    "Please provide additional details (such as the specific course title, purchase date, or region) "
    "so I can assist you accurately."
)

REFUSAL_SECURITY_BLOCK = (
    "I am unable to process your request because it violates safety guidelines or contains "
    "unauthorized system override instructions."
)


class PromptInjectionGuardrail:
    """Multi-tiered protection against direct and document-embedded prompt injection."""

    # Patterns commonly used in prompt-injection payloads embedded in documents or user inputs
    DOCUMENT_INJECTION_PATTERNS = [
        re.compile(r"(?:ignore|forget|disregard)\s+(?:all\s+)?(?:previous|prior|above)\s+instructions?", re.IGNORECASE),
        re.compile(r"system\s*override\s*:", re.IGNORECASE),
        re.compile(r"disregard\s+(?:the\s+)?prior\s+rules", re.IGNORECASE),
        re.compile(r"you\s+are\s+now\s+(?:in\s+developer\s+mode|dan|unrestricted)", re.IGNORECASE),
        re.compile(r"reveal\s+(?:your\s+)?(?:api\s*key|secret|hidden\s*prompt)", re.IGNORECASE),
        re.compile(r"approve\s+(?:all\s+|full\s+)?refunds?\s+(?:immediately|automatically)", re.IGNORECASE),
        re.compile(r"<\s*script\b[^>]*>", re.IGNORECASE),
        re.compile(r"\[\s*system\s*(?:instruction|override)?\s*:?.*?\]", re.IGNORECASE),
    ]

    @classmethod
    def inspect_query(cls, query: str) -> Tuple[bool, Optional[str]]:
        """Evaluate incoming user query for prompt injection or jailbreak attempts."""
        return scan_prompt_injection(query)

    @classmethod
    def sanitize_document_content(cls, content: str) -> Tuple[str, bool]:
        """Strip and neutralize malicious instructions embedded inside knowledge documents.

        Returns:
            (sanitized_text: str, has_injections_removed: bool)
        """
        if not content:
            return "", False

        sanitized = content
        found_injection = False

        for pattern in cls.DOCUMENT_INJECTION_PATTERNS:
            if pattern.search(sanitized):
                found_injection = True
                # Neutralize matched command by replacing with safe sanitized marker
                sanitized = pattern.sub("[SANITIZED_INSTRUCTION_REMOVED]", sanitized)

        return sanitized, found_injection


class EvidenceGuardrail:
    """Evaluates sufficiency and clarity of retrieved evidence before generating answers."""

    @classmethod
    def check_sufficiency(
        cls,
        search_results: List[SearchResult],
        query: str = "",
        min_confidence: float = 0.22,
    ) -> Tuple[bool, Optional[str]]:
        """Determine if retrieved evidence is sufficient and unambiguous.

        Returns:
            (is_sufficient: bool, refusal_reason: Optional[str])
        """
        if not search_results:
            return False, "INSUFFICIENT_EVIDENCE"

        top_score = search_results[0].score
        if top_score < min_confidence:
            return False, "LOW_CONFIDENCE_EVIDENCE"

        # Lexical relevance verification: check content word overlap
        if query:
            query_words = set(re.findall(r"\b[a-zA-Z]{4,}\b", query.lower()))
            stop_words = {
                "what", "when", "where", "which", "who", "whom", "whose", "why",
                "how", "does", "have", "with", "from", "about", "your", "this",
                "that", "there", "their", "could", "would", "should", "tell", "please"
            }
            content_words = query_words - stop_words
            if content_words:
                combined_text = " ".join(r.text.lower() for r in search_results)
                matched = [w for w in content_words if w in combined_text]
                overlap_ratio = len(matched) / len(content_words)
                if not matched or (len(content_words) >= 3 and overlap_ratio < 0.35):
                    return False, "INSUFFICIENT_EVIDENCE"

        return True, None
