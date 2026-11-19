"""Unit tests for Day 3: Document Loading, Metadata Extraction, Text Chunking, and Embeddings."""

from pathlib import Path
import pytest
import numpy as np

from src.modules.rag_engine.document_loader import (
    DocumentLoader,
    DocumentLoadingError,
    LoadedDocument,
)
from src.modules.rag_engine.chunker import DocumentChunk, TextChunker
from src.modules.rag_engine.embeddings import EmbeddingEngine

BASE_DIR = Path(__file__).resolve().parent.parent.parent


# --- 1. Document Loader Tests ---
def test_load_markdown_document():
    md_path = BASE_DIR / "datasets" / "troubleshooting_guides" / "installation_guide.md"
    docs = DocumentLoader.load_file(md_path)
    assert len(docs) == 1
    doc = docs[0]
    assert "Power BI" in doc.content
    assert doc.metadata["file_type"] == "md"
    assert doc.metadata["filename"] == "installation_guide.md"
    assert doc.metadata["title"] == "Installation Guide"
    assert doc.doc_id != ""


def test_load_structured_json_policy():
    json_path = BASE_DIR / "datasets" / "policies" / "refund_policy_active.json"
    docs = DocumentLoader.load_file(json_path)
    assert len(docs) == 1
    doc = docs[0]
    assert "100% money-back refund" in doc.content
    assert doc.metadata["version"] == "2.0"
    assert doc.metadata["access_level"] == "public"
    assert doc.metadata["effective_date"] == "2026-01-01T00:00:00Z"
    assert doc.metadata["expiry_date"] == "2026-12-31T23:59:59Z"


def test_load_faq_json_list():
    faq_path = BASE_DIR / "datasets" / "product_faqs" / "course_faqs.json"
    docs = DocumentLoader.load_file(faq_path)
    assert len(docs) == 4
    first_faq = docs[0]
    assert "Question:" in first_faq.content
    assert "Answer:" in first_faq.content
    assert first_faq.metadata["category"] == "eligibility"
    assert first_faq.metadata["product"] == "Data Science Bootcamp"


def test_load_csv_faqs():
    csv_path = (
        BASE_DIR
        / "GEN---AI-course"
        / "customer_service_chatbot_LLM"
        / "dataset"
        / "dataset.csv"
    )
    docs = DocumentLoader.load_file(csv_path)
    # The dataset CSV has 76 multi-line FAQ records spanning 254 lines
    assert len(docs) == 76
    assert "Question:" in docs[0].content
    assert docs[0].metadata["file_type"] == "csv"


def test_load_directory_recursive():
    policies_dir = BASE_DIR / "datasets" / "policies"
    docs = DocumentLoader.load_directory(policies_dir, recursive=False)
    assert len(docs) >= 3  # active, historical, future, internal
    filenames = [d.metadata["filename"] for d in docs]
    assert "refund_policy_active.json" in filenames


def test_loader_error_handling(tmp_path):
    with pytest.raises(FileNotFoundError):
        DocumentLoader.load_file(tmp_path / "non_existent.txt")

    bad_file = tmp_path / "test.exe"
    bad_file.write_bytes(b"binary payload")
    with pytest.raises(DocumentLoadingError):
        DocumentLoader.load_file(bad_file)


# --- 2. Text Chunker Tests ---
def test_text_chunker_basic():
    text = (
        "This is paragraph one explaining customer refunds in detail.\n\n"
        "This is paragraph two explaining technical prerequisites.\n\n"
        "This is paragraph three describing SLA escalations and business hours."
    )
    doc = LoadedDocument(
        content=text,
        metadata={"filename": "test.txt", "version": "1.0", "access_level": "public"},
    )
    chunker = TextChunker(chunk_size=120, chunk_overlap=20)
    chunks = chunker.chunk_document(doc)

    assert len(chunks) >= 2
    for chunk in chunks:
        assert isinstance(chunk, DocumentChunk)
        assert len(chunk.text) <= 150  # Boundary check
        assert chunk.metadata["version"] == "1.0"
        assert chunk.metadata["access_level"] == "public"
        assert chunk.chunk_id != ""
        assert chunk.char_count > 0
        assert chunk.token_estimate > 0


def test_chunker_overlap_validation():
    with pytest.raises(ValueError, match="chunk_overlap must be strictly less"):
        TextChunker(chunk_size=100, chunk_overlap=100)


def test_chunker_empty_document():
    doc = LoadedDocument(content="", metadata={"filename": "empty.txt"})
    chunker = TextChunker()
    chunks = chunker.chunk_document(doc)
    assert len(chunks) == 0


def test_batch_chunking():
    docs = [
        LoadedDocument(content="Short note 1", metadata={"id": 1}),
        LoadedDocument(content="Short note 2", metadata={"id": 2}),
    ]
    chunker = TextChunker(chunk_size=100, chunk_overlap=10)
    chunks = chunker.chunk_documents(docs)
    assert len(chunks) == 2
    assert chunks[0].text == "Short note 1"
    assert chunks[1].text == "Short note 2"


# --- 3. Embedding Engine Tests ---
def test_embeddings_dimension_and_normalization():
    engine = EmbeddingEngine(force_fallback=True)
    vec = engine.embed_query("What is your refund policy?")
    assert len(vec) == 384
    norm = np.linalg.norm(vec)
    assert pytest.approx(norm, abs=1e-3) == 1.0


def test_batch_embeddings():
    engine = EmbeddingEngine(force_fallback=True)
    texts = [
        "Refund inquiry for order 123",
        "Technical problem with Python installation",
        "How do I access course videos?",
    ]
    vectors = engine.embed_documents(texts)
    assert len(vectors) == 3
    for v in vectors:
        assert len(v) == 384
        assert pytest.approx(np.linalg.norm(v), abs=1e-3) == 1.0


def test_cosine_similarity():
    engine = EmbeddingEngine(force_fallback=True)
    q1 = "How can I request a course refund?"
    q2 = "I want a refund for my course payment"
    q_unrelated = "Mac operating system virtual machine hardware specifications"

    v1 = engine.embed_query(q1)
    v2 = engine.embed_query(q2)
    v_unrelated = engine.embed_query(q_unrelated)

    # Identical query should yield 1.0
    sim_self = EmbeddingEngine.cosine_similarity(v1, v1)
    assert pytest.approx(sim_self, abs=1e-4) == 1.0

    # Semantic similarity check
    sim_related = EmbeddingEngine.cosine_similarity(v1, v2)
    sim_diff = EmbeddingEngine.cosine_similarity(v1, v_unrelated)
    assert sim_related > sim_diff
    assert sim_related > 0.4


def test_cosine_similarity_dimension_mismatch():
    with pytest.raises(ValueError, match="Vector dimension mismatch"):
        EmbeddingEngine.cosine_similarity([1.0, 0.0], [1.0, 0.0, 0.0])

