"""Recursive character text chunking with metadata inheritance for RAG."""

from dataclasses import dataclass, field
import hashlib
import re
from typing import Any, Dict, List, Optional
from src.modules.rag_engine.document_loader import LoadedDocument


@dataclass
class DocumentChunk:
    """A granular chunk of a document ready for vector embedding and retrieval."""
    chunk_id: str
    doc_id: str
    text: str
    metadata: Dict[str, Any] = field(default_factory=dict)
    chunk_index: int = 0
    char_count: int = 0
    token_estimate: int = 0

    def __post_init__(self):
        self.char_count = len(self.text)
        self.token_estimate = max(1, len(self.text) // 4)
        if not self.chunk_id:
            raw = f"{self.doc_id}:{self.chunk_index}:{self.text[:30]}".encode("utf-8")
            self.chunk_id = hashlib.sha256(raw).hexdigest()[:16]


class TextChunker:
    """Recursive semantic character chunker with context overlap."""

    def __init__(
        self,
        chunk_size: int = 500,
        chunk_overlap: int = 50,
        separators: Optional[List[str]] = None,
    ):
        if chunk_overlap >= chunk_size:
            raise ValueError("chunk_overlap must be strictly less than chunk_size")
        self.chunk_size = chunk_size
        self.chunk_overlap = chunk_overlap
        self.separators = separators or ["\n\n", "\n", ". ", "? ", "! ", " ", ""]

    def chunk_document(self, doc: LoadedDocument) -> List[DocumentChunk]:
        """Split a loaded document into ordered chunks preserving metadata."""
        if not doc.content.strip():
            return []

        text_splits = self.split_text(doc.content)
        chunks: List[DocumentChunk] = []

        for idx, split_text in enumerate(text_splits):
            chunk_meta = dict(doc.metadata)
            chunk_meta["chunk_index"] = idx
            chunk_meta["total_chunks"] = len(text_splits)
            chunk_meta["doc_id"] = doc.doc_id

            chunk = DocumentChunk(
                chunk_id="",
                doc_id=doc.doc_id,
                text=split_text.strip(),
                metadata=chunk_meta,
                chunk_index=idx,
            )
            chunks.append(chunk)

        return chunks

    def chunk_documents(self, docs: List[LoadedDocument]) -> List[DocumentChunk]:
        """Batch chunk a list of documents."""
        all_chunks: List[DocumentChunk] = []
        for doc in docs:
            all_chunks.extend(self.chunk_document(doc))
        return all_chunks

    def split_text(self, text: str) -> List[str]:
        """Recursively split text into segments within chunk_size boundaries."""
        return self._recursive_split(text, self.separators)

    def _recursive_split(self, text: str, separators: List[str]) -> List[str]:
        """Internal recursive splitting algorithm."""
        final_chunks: List[str] = []
        separator = separators[-1]
        new_separators = []

        for i, sep in enumerate(separators):
            if sep == "":
                separator = ""
                break
            if sep in text:
                separator = sep
                new_separators = separators[i + 1 :]
                break

        # Split text by current separator
        splits = text.split(separator) if separator else list(text)

        # Merge splits within chunk_size while considering overlap
        current_doc: List[str] = []
        total_len = 0

        for s in splits:
            s_len = len(s) + (len(separator) if current_doc else 0)
            if total_len + s_len > self.chunk_size:
                if total_len > 0:
                    merged = separator.join(current_doc).strip()
                    if merged:
                        if len(merged) > self.chunk_size and new_separators:
                            final_chunks.extend(self._recursive_split(merged, new_separators))
                        else:
                            final_chunks.append(merged)

                    # Handle overlap by keeping trailing tokens
                    while total_len > self.chunk_overlap and current_doc:
                        removed = current_doc.pop(0)
                        total_len -= len(removed) + (len(separator) if current_doc else 0)

                current_doc.append(s)
                total_len = sum(len(x) for x in current_doc) + len(separator) * (len(current_doc) - 1)
            else:
                current_doc.append(s)
                total_len += s_len

        if current_doc:
            merged = separator.join(current_doc).strip()
            if merged:
                if len(merged) > self.chunk_size and new_separators:
                    final_chunks.extend(self._recursive_split(merged, new_separators))
                else:
                    final_chunks.append(merged)

        return [c for c in final_chunks if c.strip()]
