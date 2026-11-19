"""Similarity retrieval with temporal policy filtering, access control, and conflict resolution."""

from dataclasses import dataclass, field
from datetime import datetime, timezone
import re
from typing import Any, Dict, List, Optional, Tuple
import dateutil.parser

from src.core.security import check_access_permission
from src.modules.rag_engine.embeddings import EmbeddingEngine
from src.modules.rag_engine.vector_store import VectorEntry, VectorStore


@dataclass
class RetrievalFilter:
    """Filter parameters for RAG retrieval."""
    user_role: str = "customer"
    target_date: Optional[datetime] = None
    is_historical: bool = False
    product: Optional[str] = None
    region: Optional[str] = None


@dataclass
class SearchResult:
    """Standardized search hit returned by the retriever."""
    chunk_id: str
    doc_id: str
    text: str
    score: float
    metadata: Dict[str, Any] = field(default_factory=dict)


class RAGRetriever:
    """Advanced similarity search engine enforcing temporal policies, RBAC, and conflict resolution."""

    def __init__(
        self,
        vector_store: VectorStore,
        embedding_engine: Optional[EmbeddingEngine] = None,
    ):
        self.vector_store = vector_store
        self.embedding_engine = embedding_engine or vector_store.embedding_engine

    def retrieve(
        self,
        query: str,
        top_k: int = 5,
        min_score: float = 0.1,
        filters: Optional[RetrievalFilter] = None,
    ) -> List[SearchResult]:
        """Query vector store and apply access control, temporal rules, and conflict resolution."""
        if not query.strip():
            return []

        retrieval_filter = filters or RetrievalFilter()
        query_vector = self.embedding_engine.embed_query(query)

        # Vector search with access level and product/region predicate
        def filter_predicate(entry: VectorEntry) -> bool:
            meta = entry.metadata
            doc_access = meta.get("access_level", "public")
            if not check_access_permission(retrieval_filter.user_role, doc_access):
                return False

            if retrieval_filter.product and meta.get("product"):
                if meta["product"].lower() not in {"general", "all courses", retrieval_filter.product.lower()}:
                    return False

            if retrieval_filter.region and meta.get("region"):
                if meta["region"].lower() not in {"global", retrieval_filter.region.lower()}:
                    return False

            return True

        raw_results = self.vector_store.search(
            query_vector=query_vector,
            top_k=top_k * 4,  # Fetch wider candidate pool before temporal/conflict filtering
            min_score=min_score,
            filter_fn=filter_predicate,
        )

        # 1. Apply Temporal Policy Filtering
        temporal_candidates = []
        now_dt = datetime.now(timezone.utc)
        target_eval_date = (
            retrieval_filter.target_date
            if (retrieval_filter.is_historical and retrieval_filter.target_date)
            else now_dt
        )

        for entry, score in raw_results:
            if self._is_temporally_valid(entry.metadata, target_eval_date, retrieval_filter.is_historical):
                temporal_candidates.append((entry, score))

        # 2. Apply Conflict Resolution (Select latest applicable policy version)
        resolved_results = self._resolve_policy_conflicts(temporal_candidates)

        # 3. Format into final SearchResult list up to top_k
        formatted: List[SearchResult] = []
        for entry, score in resolved_results[:top_k]:
            formatted.append(
                SearchResult(
                    chunk_id=entry.entry_id,
                    doc_id=entry.doc_id,
                    text=entry.text,
                    score=round(score, 4),
                    metadata=entry.metadata,
                )
            )

        return formatted

    def _is_temporally_valid(
        self,
        metadata: Dict[str, Any],
        eval_date: datetime,
        is_historical_query: bool,
    ) -> bool:
        """Evaluate if the document policy was active on the target date."""
        eff_str = metadata.get("effective_date")
        exp_str = metadata.get("expiry_date")

        # Non-policy or unversioned documents without dates are always considered valid
        if not eff_str and not exp_str:
            return True

        eff_dt = self._parse_datetime(eff_str)
        exp_dt = self._parse_datetime(exp_str)

        if not is_historical_query:
            # Current query: MUST NOT be future policy (eff_dt > eval_date)
            if eff_dt and eff_dt > eval_date:
                return False
            # Current query: MUST NOT be expired policy (exp_dt < eval_date)
            if exp_dt and exp_dt < eval_date:
                return False
            return True
        else:
            # Historical query: document MUST have been active at eval_date
            if eff_dt and eval_date < eff_dt:
                return False
            if exp_dt and eval_date > exp_dt:
                return False
            return True

    @staticmethod
    def _parse_datetime(dt_val: Any) -> Optional[datetime]:
        """Convert ISO string or datetime object to timezone-aware UTC datetime."""
        if not dt_val:
            return None
        if isinstance(dt_val, datetime):
            if dt_val.tzinfo is None:
                return dt_val.replace(tzinfo=timezone.utc)
            return dt_val
        try:
            parsed = dateutil.parser.isoparse(str(dt_val))
            if parsed.tzinfo is None:
                parsed = parsed.replace(tzinfo=timezone.utc)
            return parsed
        except Exception:
            return None

    def _resolve_policy_conflicts(
        self,
        candidates: List[Tuple[VectorEntry, float]],
    ) -> List[Tuple[VectorEntry, float]]:
        """Resolve conflicting policies by grouping and retaining the highest version."""
        if not candidates:
            return []

        # Group by policy identity (filename or canonical title base)
        groups: Dict[str, List[Tuple[VectorEntry, float]]] = {}
        for entry, score in candidates:
            title = entry.metadata.get("title", "")
            # Extract common base name (e.g., 'Course Refund Policy' from 'Course Refund Policy 2026')
            canonical_key = re.sub(r"\d{4}|\(.*\)", "", title).strip().lower()
            if not canonical_key:
                canonical_key = entry.doc_id

            if canonical_key not in groups:
                groups[canonical_key] = []
            groups[canonical_key].append((entry, score))

        final_candidates: List[Tuple[VectorEntry, float]] = []

        for canonical_key, group in groups.items():
            if len(group) == 1:
                final_candidates.append(group[0])
                continue

            # Multi-version conflict: sort by version tag descending, then score
            def version_sort_key(item: Tuple[VectorEntry, float]):
                ver_str = str(item[0].metadata.get("version", "1.0"))
                try:
                    # Parse version numbers like '2.0' -> (2, 0)
                    parts = tuple(int(p) for p in re.findall(r"\d+", ver_str))
                    return (parts, item[1])
                except Exception:
                    return ((1, 0), item[1])

            sorted_group = sorted(group, key=version_sort_key, reverse=True)
            # Pick highest version
            best_version = sorted_group[0][0].metadata.get("version")
            for item in sorted_group:
                if item[0].metadata.get("version") == best_version:
                    final_candidates.append(item)

        # Sort remaining candidates by score
        final_candidates.sort(key=lambda x: x[1], reverse=True)
        return final_candidates
