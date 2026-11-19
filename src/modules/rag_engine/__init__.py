"""RAG Engine module: Loaders, chunkers, embeddings, vector stores, and retrievers."""

from src.modules.rag_engine.chunker import DocumentChunk, TextChunker
from src.modules.rag_engine.document_loader import (
    DocumentLoader,
    DocumentLoadingError,
    LoadedDocument,
)
from src.modules.rag_engine.embeddings import EmbeddingEngine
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
]
