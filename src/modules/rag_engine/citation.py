"""Citation tracking, formatting, and grounding verification for RAG."""

from dataclasses import dataclass
import re
from typing import Any, Dict, List, Optional, Tuple
from src.modules.rag_engine.retriever import SearchResult


@dataclass
class Citation:
    """Detailed attribution for a factual statement."""
    source_file: str
    doc_id: str
    version: str
    title: str
    access_level: str
    chunk_id: str
    section_title: Optional[str] = None
    snippet: str = ""

    def formatted_citation(self) -> str:
        """Render standard readable citation tag."""
        parts = [f"Source: {self.source_file}"]
        if self.version:
            parts.append(f"v{self.version}")
        if self.title and self.title.lower() != self.source_file.lower():
            parts.append(self.title)
        if self.section_title:
            parts.append(self.section_title)
        return f"[{', '.join(parts)}]"


class CitationEngine:
    """Manages citation binding, response attribution, and hallucination grounding checks."""

    @classmethod
    def build_citations(cls, search_results: List[SearchResult]) -> List[Citation]:
        """Transform search results into deduplicated, structured citations."""
        citations: List[Citation] = []
        seen_sources = set()

        for res in search_results:
            meta = res.metadata
            source_file = meta.get("filename") or meta.get("source", "Knowledge Base")
            ver = str(meta.get("version", "1.0"))
            unique_key = f"{source_file}:{ver}"

            if unique_key in seen_sources:
                continue
            seen_sources.add(unique_key)

            snippet = res.text[:120] + "..." if len(res.text) > 120 else res.text
            citations.append(
                Citation(
                    source_file=source_file,
                    doc_id=res.doc_id,
                    version=ver,
                    title=meta.get("title", ""),
                    access_level=meta.get("access_level", "public"),
                    chunk_id=res.chunk_id,
                    section_title=meta.get("section_title"),
                    snippet=snippet,
                )
            )

        return citations

    @classmethod
    def format_citations_footer(cls, citations: List[Citation]) -> str:
        """Create a standardized citations block for assistant responses."""
        if not citations:
            return ""

        tags = [c.formatted_citation() for c in citations]
        return "\n\nSources & Citations:\n" + "\n".join(f"- {tag}" for tag in tags)

    @classmethod
    def verify_grounding(
        cls,
        answer: str,
        retrieved_contexts: List[str],
    ) -> Tuple[float, List[str]]:
        """Verify whether factual claims in answer are grounded in retrieved evidence.

        Returns:
            (grounding_score: float, unsupported_claims: List[str])
        """
        if not answer or not retrieved_contexts:
            return 0.0, ["No context provided to ground the answer."]

        combined_context = " ".join(retrieved_contexts).lower()
        sentences = [s.strip() for s in re.split(r"[.!?]", answer) if len(s.strip()) > 10]

        if not sentences:
            return 1.0, []

        supported_count = 0
        unsupported: List[str] = []

        for sent in sentences:
            # Skip boilerplate and polite phrasing
            if any(phrase in sent.lower() for phrase in ["hello", "how can i help", "according to", "as per our policy"]):
                supported_count += 1
                continue

            words = set(re.findall(r"\w{4,}", sent.lower()))
            if not words:
                supported_count += 1
                continue

            # Check overlap against context
            overlap = [w for w in words if w in combined_context]
            ratio = len(overlap) / len(words)

            if ratio >= 0.40:
                supported_count += 1
            else:
                unsupported.append(sent)

        grounding_score = round(supported_count / len(sentences), 4)
        return grounding_score, unsupported
