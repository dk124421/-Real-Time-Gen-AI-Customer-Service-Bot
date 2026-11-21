"""RAG Engine module: Loaders, chunkers, embeddings, vector stores, retrievers, citations, and assistant."""

from src.modules.rag_engine.assistant import (
    AssistantResponse,
    KnowledgeAssistant,
)
from src.modules.rag_engine.chunker import DocumentChunk, TextChunker
from src.modules.rag_engine.citation import Citation, CitationEngine
from src.modules.rag_engine.document_loader import (
    DocumentLoader,
    DocumentLoadingError,
    LoadedDocument,
)
from src.modules.rag_engine.embeddings import EmbeddingEngine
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
from src.modules.rag_engine.vector_store import VectorEntry, VectorStore

__all__ = [
    "DocumentLoader",
    "LoadedDocument",
    "DocumentLoadingError",
    "TextChunker",
    "DocumentChunk",
    "EmbeddingEngine",
    "VectorStore",
    "VectorEntry",
    "RAGRetriever",
    "RetrievalFilter",
    "SearchResult",
    "Citation",
    "CitationEngine",
    "PromptInjectionGuardrail",
    "EvidenceGuardrail",
    "REFUSAL_INSUFFICIENT_EVIDENCE",
    "REFUSAL_AMBIGUOUS_EVIDENCE",
    "REFUSAL_SECURITY_BLOCK",
    "KnowledgeAssistant",
    "AssistantResponse",
]
