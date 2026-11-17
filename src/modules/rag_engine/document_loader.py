"""Multi-format document loaders with rich metadata extraction for RAG."""

import csv
from dataclasses import dataclass, field
import hashlib
import json
import os
from pathlib import Path
from typing import Any, Dict, List, Optional, Union

try:
    import PyPDF2
except ImportError:
    PyPDF2 = None


class DocumentLoadingError(Exception):
    """Raised when document loading fails."""
    pass


@dataclass
class LoadedDocument:
    """Standardized representation of an ingested document."""
    content: str
    metadata: Dict[str, Any] = field(default_factory=dict)
    doc_id: str = ""

    def __post_init__(self):
        if not self.doc_id:
            # Deterministic hash ID based on content and source
            source = str(self.metadata.get("source", "unknown"))
            hash_input = f"{source}:{self.content[:100]}".encode("utf-8")
            self.doc_id = hashlib.sha256(hash_input).hexdigest()[:16]


class DocumentLoader:
    """Universal multi-format document loader supporting txt, md, json, csv, and pdf."""

    SUPPORTED_EXTENSIONS = {".txt", ".md", ".json", ".csv", ".pdf"}

    @classmethod
    def load_file(cls, file_path: Union[str, Path], default_metadata: Optional[Dict[str, Any]] = None) -> List[LoadedDocument]:
        """Load and extract text with metadata from a single file."""
        path = Path(file_path)
        if not path.exists():
            raise FileNotFoundError(f"Document file not found: {path}")

        ext = path.suffix.lower()
        if ext not in cls.SUPPORTED_EXTENSIONS:
            raise DocumentLoadingError(f"Unsupported file format: {ext}. Supported: {cls.SUPPORTED_EXTENSIONS}")

        base_meta = {
            "source": str(path.resolve()),
            "filename": path.name,
            "file_type": ext.lstrip("."),
            "version": "1.0",
            "product": "General",
            "region": "Global",
            "access_level": "public",
            "effective_date": None,
            "expiry_date": None,
        }
        if default_metadata:
            base_meta.update(default_metadata)

        if ext in {".txt", ".md"}:
            return cls._load_text_or_markdown(path, base_meta)
        elif ext == ".json":
            return cls._load_json(path, base_meta)
        elif ext == ".csv":
            return cls._load_csv(path, base_meta)
        elif ext == ".pdf":
            return cls._load_pdf(path, base_meta)
        else:
            raise DocumentLoadingError(f"Unhandled extension: {ext}")

    @classmethod
    def load_directory(
        cls,
        dir_path: Union[str, Path],
        recursive: bool = True,
        default_metadata: Optional[Dict[str, Any]] = None,
    ) -> List[LoadedDocument]:
        """Recursively load all supported documents from a directory."""
        directory = Path(dir_path)
        if not directory.exists() or not directory.is_dir():
            raise NotADirectoryError(f"Directory not found: {directory}")

        documents: List[LoadedDocument] = []
        pattern = "**/*" if recursive else "*"
        for item in directory.glob(pattern):
            if item.is_file() and item.suffix.lower() in cls.SUPPORTED_EXTENSIONS:
                try:
                    docs = cls.load_file(item, default_metadata=default_metadata)
                    documents.extend(docs)
                except Exception as exc:
                    # Record failure as warning or continue
                    continue
        return documents

    @classmethod
    def _load_text_or_markdown(cls, path: Path, base_meta: Dict[str, Any]) -> List[LoadedDocument]:
        """Load plaintext or Markdown files."""
        try:
            content = path.read_text(encoding="utf-8")
        except UnicodeDecodeError:
            content = path.read_text(encoding="latin-1")

        if not content.strip():
            return []

        meta = dict(base_meta)
        meta["title"] = path.stem.replace("_", " ").title()
        return [LoadedDocument(content=content.strip(), metadata=meta)]

    @classmethod
    def _load_json(cls, path: Path, base_meta: Dict[str, Any]) -> List[LoadedDocument]:
        """Load structured JSON documents, policies, or FAQ lists."""
        try:
            raw_data = json.loads(path.read_text(encoding="utf-8"))
        except Exception as exc:
            raise DocumentLoadingError(f"Invalid JSON in {path.name}: {exc}") from exc

        # Case 1: Structured document/policy with metadata and sections/content
        if isinstance(raw_data, dict):
            meta = dict(base_meta)
            # Inherit explicit metadata from JSON if present
            json_meta = raw_data.get("metadata", {})
            if isinstance(json_meta, dict):
                for key in ["version", "product", "region", "access_level", "effective_date", "expiry_date", "title"]:
                    if key in json_meta:
                        meta[key] = json_meta[key]

            # Content can be under 'content', 'body', 'policy_text', or 'sections'
            if "content" in raw_data and isinstance(raw_data["content"], str):
                return [LoadedDocument(content=raw_data["content"].strip(), metadata=meta)]
            elif "sections" in raw_data and isinstance(raw_data["sections"], list):
                docs = []
                for idx, sec in enumerate(raw_data["sections"]):
                    sec_meta = dict(meta)
                    sec_title = sec.get("title", f"Section {idx+1}") if isinstance(sec, dict) else f"Section {idx+1}"
                    sec_text = sec.get("content", str(sec)) if isinstance(sec, dict) else str(sec)
                    sec_meta["section_title"] = sec_title
                    docs.append(LoadedDocument(content=sec_text.strip(), metadata=sec_meta))
                return docs
            elif "faqs" in raw_data and isinstance(raw_data["faqs"], list):
                return cls._parse_faq_list(raw_data["faqs"], meta)
            else:
                # Stringify whole JSON if no specific schema
                return [LoadedDocument(content=json.dumps(raw_data, indent=2), metadata=meta)]

        # Case 2: Array of FAQ items or documents
        elif isinstance(raw_data, list):
            return cls._parse_faq_list(raw_data, base_meta)

        return []

    @classmethod
    def _parse_faq_list(cls, faq_list: List[Any], base_meta: Dict[str, Any]) -> List[LoadedDocument]:
        """Convert a list of FAQ dictionaries into standardized LoadedDocuments."""
        docs = []
        for idx, item in enumerate(faq_list):
            if isinstance(item, dict):
                q = item.get("question") or item.get("prompt") or ""
                a = item.get("answer") or item.get("response") or ""
                if q or a:
                    content = f"Question: {q}\nAnswer: {a}"
                    meta = dict(base_meta)
                    meta["faq_index"] = idx
                    meta["question"] = q
                    for k in ["product", "category", "version", "access_level"]:
                        if k in item:
                            meta[k] = item[k]
                    docs.append(LoadedDocument(content=content, metadata=meta))
        return docs

    @classmethod
    def _load_csv(cls, path: Path, base_meta: Dict[str, Any]) -> List[LoadedDocument]:
        """Load tabular CSV files (like FAQs) with prompt/response or question/answer columns."""
        docs = []
        try:
            with open(path, mode="r", encoding="utf-8", errors="replace") as f:
                reader = csv.DictReader(f)
                for idx, row in enumerate(reader):
                    # Check common question/prompt columns
                    q = row.get("prompt") or row.get("question") or row.get("Query") or ""
                    a = row.get("response") or row.get("answer") or row.get("Response") or ""
                    if q or a:
                        content = f"Question: {q.strip()}\nAnswer: {a.strip()}"
                    else:
                        # Fallback: join row pairs
                        content = " | ".join(f"{k}: {v}" for k, v in row.items() if v)

                    if content.strip():
                        meta = dict(base_meta)
                        meta["row_index"] = idx
                        meta["question"] = q.strip()
                        docs.append(LoadedDocument(content=content.strip(), metadata=meta))
        except Exception as exc:
            raise DocumentLoadingError(f"Failed to read CSV {path.name}: {exc}") from exc
        return docs

    @classmethod
    def _load_pdf(cls, path: Path, base_meta: Dict[str, Any]) -> List[LoadedDocument]:
        """Load text from PDF files using PyPDF2."""
        if PyPDF2 is None:
            raise DocumentLoadingError("PyPDF2 is not installed for PDF reading.")

        docs = []
        try:
            with open(path, "rb") as f:
                reader = PyPDF2.PdfReader(f)
                full_text = []
                for page_idx, page in enumerate(reader.pages):
                    page_text = page.extract_text() or ""
                    if page_text.strip():
                        full_text.append(page_text.strip())

                if full_text:
                    content = "\n\n".join(full_text)
                    meta = dict(base_meta)
                    meta["total_pages"] = len(reader.pages)
                    meta["title"] = path.stem.replace("_", " ").title()
                    docs.append(LoadedDocument(content=content, metadata=meta))
        except Exception as exc:
            raise DocumentLoadingError(f"Failed to read PDF {path.name}: {exc}") from exc
        return docs
