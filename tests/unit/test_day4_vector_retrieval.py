"""Unit tests for Day 4: Vector Store, Document Metadata, Similarity Retrieval, RBAC, and Temporal Filtering."""

from datetime import datetime, timezone
from pathlib import Path
import pytest

from src.modules.rag_engine.chunker import TextChunker
from src.modules.rag_engine.document_loader import DocumentLoader
from src.modules.rag_engine.embeddings import EmbeddingEngine
from src.modules.rag_engine.retriever import RAGRetriever, RetrievalFilter
from src.modules.rag_engine.vector_store import VectorStore

BASE_DIR = Path(__file__).resolve().parent.parent.parent


@pytest.fixture
def populated_vector_store():
    """Populate a VectorStore with test documents covering policies, FAQs, and guides."""
    embedding_engine = EmbeddingEngine(force_fallback=True)
    store = VectorStore(embedding_engine=embedding_engine)
    chunker = TextChunker(chunk_size=400, chunk_overlap=40)

    # Load policies
    policies_dir = BASE_DIR / "datasets" / "policies"
    policy_docs = DocumentLoader.load_directory(policies_dir)
    policy_chunks = chunker.chunk_documents(policy_docs)
    store.add_chunks(policy_chunks)

    # Load FAQs
    faq_path = BASE_DIR / "datasets" / "product_faqs" / "course_faqs.json"
    faq_docs = DocumentLoader.load_file(faq_path)
    faq_chunks = chunker.chunk_documents(faq_docs)
    store.add_chunks(faq_chunks)

    return store


# --- 1. Vector Store Functionality Tests ---
def test_vector_store_add_and_count(populated_vector_store):
    assert populated_vector_store.count() > 0


def test_vector_store_delete_by_doc_id(populated_vector_store):
    initial_count = populated_vector_store.count()
    # Pick first entry
    first_entry = next(iter(populated_vector_store.entries.values()))
    target_doc_id = first_entry.doc_id

    deleted = populated_vector_store.delete_by_doc_id(target_doc_id)
    assert deleted > 0
    assert populated_vector_store.count() == initial_count - deleted


def test_vector_store_save_and_load(tmp_path, populated_vector_store):
    save_path = tmp_path / "test_index.json"
    populated_vector_store.save(save_path)
    assert save_path.exists()

    loaded_store = VectorStore.load(save_path, embedding_engine=populated_vector_store.embedding_engine)
    assert loaded_store.count() == populated_vector_store.count()

    q_vec = loaded_store.embedding_engine.embed_query("refund")
    res_orig = populated_vector_store.search(q_vec, top_k=2)
    res_loaded = loaded_store.search(q_vec, top_k=2)
    assert len(res_orig) == len(res_loaded)
    assert res_orig[0][0].entry_id == res_loaded[0][0].entry_id


# --- 2. Similarity Retrieval & Score Threshold Tests ---
def test_similarity_search_ranking(populated_vector_store):
    retriever = RAGRetriever(vector_store=populated_vector_store)
    results = retriever.retrieve("What is your refund policy?", top_k=3)
    assert len(results) > 0
    # Results should be sorted descending by score
    scores = [r.score for r in results]
    assert scores == sorted(scores, reverse=True)


def test_similarity_search_min_score(populated_vector_store):
    retriever = RAGRetriever(vector_store=populated_vector_store)
    # Query with unreasonably high min_score should return empty
    results = retriever.retrieve("completely unrelated quantum teleportation query", min_score=0.99)
    assert len(results) == 0


# --- 3. Role-Based Access Control (RBAC) Filtering Tests ---
def test_rbac_filtering_customer_vs_agent(populated_vector_store):
    retriever = RAGRetriever(vector_store=populated_vector_store)

    # Customer query should NOT see internal escalation policy
    customer_filter = RetrievalFilter(user_role="customer")
    customer_results = retriever.retrieve(
        "Internal agent guidance course credits and SLA escalation",
        top_k=5,
        filters=customer_filter,
    )
    for res in customer_results:
        assert res.metadata.get("access_level") == "public"

    # Agent query SHOULD be able to see internal escalation policy
    agent_filter = RetrievalFilter(user_role="agent")
    agent_results = retriever.retrieve(
        "Internal agent guidance course credits and SLA escalation",
        top_k=5,
        filters=agent_filter,
    )
    access_levels = [r.metadata.get("access_level") for r in agent_results]
    assert "internal" in access_levels


# --- 4. Temporal Policy Filtering Tests (Task 4 Core) ---
def test_current_query_temporal_filtering(populated_vector_store):
    """Current queries must select active 2026 policy, ignoring 2024 expired & 2027 future policies."""
    retriever = RAGRetriever(vector_store=populated_vector_store)
    current_filter = RetrievalFilter(user_role="customer", is_historical=False)

    results = retriever.retrieve("refund money-back policy", top_k=5, filters=current_filter)
    assert len(results) > 0

    # Ensure none of the returned results are expired (2024) or future-dated (2027)
    for res in results:
        eff = res.metadata.get("effective_date")
        exp = res.metadata.get("expiry_date")
        ver = res.metadata.get("version")
        if eff and exp:
            # Must be the 2026 version (v2.0)
            assert ver == "2.0"
            assert "2026" in eff


def test_historical_query_temporal_filtering(populated_vector_store):
    """Historical query for 2024 must retrieve the 2024 policy, ignoring 2026 and 2027."""
    retriever = RAGRetriever(vector_store=populated_vector_store)
    target_dt = datetime(2024, 6, 15, 12, 0, tzinfo=timezone.utc)
    hist_filter = RetrievalFilter(
        user_role="customer",
        is_historical=True,
        target_date=target_dt,
    )

    results = retriever.retrieve("refund money-back policy", top_k=5, filters=hist_filter)
    assert len(results) > 0

    # The top retrieved policy must be version 1.0 (2024 edition)
    first_policy = results[0]
    assert first_policy.metadata.get("version") == "1.0"
    assert "2024" in first_policy.metadata.get("effective_date")
    assert "20% administrative handling fee" in first_policy.text


# --- 5. Conflict Resolution Tests (Task 4 Core) ---
def test_conflict_resolution_selects_latest_version(populated_vector_store):
    """When multiple applicable policies exist on the same topic, the highest version is selected."""
    retriever = RAGRetriever(vector_store=populated_vector_store)
    results = retriever.retrieve("Course Refund Policy", top_k=3)
    assert len(results) > 0
    # Top result should be the active version 2.0
    assert results[0].metadata.get("version") == "2.0"
