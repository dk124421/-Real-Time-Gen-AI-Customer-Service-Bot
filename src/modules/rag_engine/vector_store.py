"""In-memory and disk-persisted vector store supporting metadata filtering."""

from dataclasses import asdict, dataclass, field
import json
import os
from pathlib import Path
import threading
from typing import Any, Callable, Dict, List, Optional, Tuple, Union
import numpy as np

from src.modules.rag_engine.chunker import DocumentChunk
from src.modules.rag_engine.embeddings import EmbeddingEngine


@dataclass
class VectorEntry:
    """An individual vector index entry."""
    entry_id: str
    doc_id: str
    text: str
    vector: List[float]
    metadata: Dict[str, Any] = field(default_factory=dict)


class VectorStore:
    """Thread-safe vector database with serialization and metadata querying."""

    def __init__(self, embedding_engine: Optional[EmbeddingEngine] = None):
        self.embedding_engine = embedding_engine or EmbeddingEngine(force_fallback=True)
        self.entries: Dict[str, VectorEntry] = {}
        self._lock = threading.RLock()

    def add_chunks(self, chunks: List[DocumentChunk]) -> int:
        """Embed and insert document chunks into the vector store."""
        if not chunks:
            return 0

        texts = [chunk.text for chunk in chunks]
        embeddings = self.embedding_engine.embed_documents(texts)

        with self._lock:
            for chunk, vec in zip(chunks, embeddings):
                entry = VectorEntry(
                    entry_id=chunk.chunk_id,
                    doc_id=chunk.doc_id,
                    text=chunk.text,
                    vector=vec,
                    metadata=chunk.metadata,
                )
                self.entries[chunk.chunk_id] = entry

        return len(chunks)

    def delete_by_doc_id(self, doc_id: str) -> int:
        """Remove all chunks associated with a specific document ID."""
        with self._lock:
            keys_to_delete = [
                eid for eid, entry in self.entries.items() if entry.doc_id == doc_id
            ]
            for eid in keys_to_delete:
                del self.entries[eid]
            return len(keys_to_delete)

    def clear(self):
        """Remove all entries from the store."""
        with self._lock:
            self.entries.clear()

    def count(self) -> int:
        """Return total number of vectors in store."""
        with self._lock:
            return len(self.entries)

    def search(
        self,
        query_vector: List[float],
        top_k: int = 5,
        min_score: float = 0.0,
        filter_fn: Optional[Callable[[VectorEntry], bool]] = None,
    ) -> List[Tuple[VectorEntry, float]]:
        """Perform cosine similarity search with optional metadata predicate."""
        with self._lock:
            if not self.entries:
                return []

            q_vec = np.array(query_vector, dtype=np.float32)
            results: List[Tuple[VectorEntry, float]] = []

            for entry in self.entries.values():
                if filter_fn is not None and not filter_fn(entry):
                    continue

                e_vec = np.array(entry.vector, dtype=np.float32)
                sim = float(np.dot(q_vec, e_vec))
                if sim >= min_score:
                    results.append((entry, sim))

            # Sort descending by similarity score
            results.sort(key=lambda x: x[1], reverse=True)
            return results[:top_k]

    def save(self, filepath: Union[str, Path]):
        """Serialize index to disk in JSON format."""
        path = Path(filepath)
        path.parent.mkdir(parents=True, exist_ok=True)

        with self._lock:
            serialized_entries = [
                {
                    "entry_id": e.entry_id,
                    "doc_id": e.doc_id,
                    "text": e.text,
                    "vector": e.vector,
                    "metadata": e.metadata,
                }
                for e in self.entries.values()
            ]
            data = {
                "version": "1.0",
                "dimension": self.embedding_engine.dimension,
                "count": len(serialized_entries),
                "entries": serialized_entries,
            }
            with open(path, "w", encoding="utf-8") as f:
                json.dump(data, f, ensure_ascii=False)

    @classmethod
    def load(cls, filepath: Union[str, Path], embedding_engine: Optional[EmbeddingEngine] = None) -> "VectorStore":
        """Load vector store from disk."""
        path = Path(filepath)
        if not path.exists():
            raise FileNotFoundError(f"Vector store file not found: {path}")

        store = cls(embedding_engine=embedding_engine)
        with open(path, "r", encoding="utf-8") as f:
            data = json.load(f)

        for item in data.get("entries", []):
            entry = VectorEntry(
                entry_id=item["entry_id"],
                doc_id=item["doc_id"],
                text=item["text"],
                vector=item["vector"],
                metadata=item["metadata"],
            )
            store.entries[entry.entry_id] = entry

        return store
