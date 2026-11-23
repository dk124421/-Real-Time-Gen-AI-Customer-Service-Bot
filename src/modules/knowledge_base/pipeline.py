"""End-to-end Knowledge Base update and validation pipeline."""

from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Dict, List, Optional, Union
from sqlalchemy.orm import Session

from src.core.telemetry import telemetry
from src.modules.knowledge_base.quarantine import QuarantineManager
from src.modules.knowledge_base.validator import DocumentValidator
from src.modules.knowledge_base.versioning import VersionManager
from src.modules.rag_engine.chunker import DocumentChunk, TextChunker
from src.modules.rag_engine.document_loader import DocumentLoader


@dataclass
class IngestionReport:
    """Standardized report for each ingested document."""
    filename: str
    status: str  # PROCESSED, DUPLICATE, QUARANTINED, FAILED
    action: str  # NEW, MODIFIED, SKIPPED, QUARANTINED
    document_id: Optional[str] = None
    version_tag: Optional[str] = None
    file_hash: str = ""
    chunk_count: int = 0
    message: str = ""
    chunks: List[DocumentChunk] = field(default_factory=list)


class IngestionPipeline:
    """Production pipeline to update and monitor the chatbot knowledge base."""

    def __init__(self, chunk_size: int = 500, chunk_overlap: int = 50):
        self.chunker = TextChunker(chunk_size=chunk_size, chunk_overlap=chunk_overlap)

    def ingest_file(self, file_path: Union[str, Path], db: Session) -> IngestionReport:
        """Process a single document through validation, deduplication, versioning, and chunking."""
        path = Path(file_path)

        # 1. Validation Stage
        val_result = DocumentValidator.validate(path)
        if not val_result.is_valid:
            quarantine_rec = QuarantineManager.quarantine_file(
                file_path=path,
                reason=val_result.error_type or "VALIDATION_FAILED",
                details=val_result.error_message or "Unknown validation error",
                db=db,
            )
            return IngestionReport(
                filename=path.name,
                status="QUARANTINED",
                action="QUARANTINED",
                file_hash=val_result.file_hash,
                message=f"File quarantined: {val_result.error_message}",
            )

        # 2. Versioning & Deduplication Stage
        doc_record, doc_version, action = VersionManager.register_document(
            validation_result=val_result,
            db=db,
        )

        if action == "DUPLICATE":
            return IngestionReport(
                filename=path.name,
                status="DUPLICATE",
                action="SKIPPED",
                document_id=doc_record.id if doc_record else None,
                version_tag=doc_version.version_tag if doc_version else None,
                file_hash=val_result.file_hash,
                message="Exact content hash matches active document; ingestion skipped.",
            )

        # 3. Document Loading & Text Chunking Stage
        try:
            loaded_docs = DocumentLoader.load_file(path)
            chunks = self.chunker.chunk_documents(loaded_docs)

            # Update version chunk count
            if doc_version:
                doc_version.chunk_count = len(chunks)
                db.commit()

            return IngestionReport(
                filename=path.name,
                status="PROCESSED",
                action=action,
                document_id=doc_record.id if doc_record else None,
                version_tag=doc_version.version_tag if doc_version else None,
                file_hash=val_result.file_hash,
                chunk_count=len(chunks),
                chunks=chunks,
                message=f"Successfully processed as {action} document with {len(chunks)} chunks.",
            )
        except Exception as exc:
            return IngestionReport(
                filename=path.name,
                status="FAILED",
                action="FAILED",
                file_hash=val_result.file_hash,
                message=f"Chunking/loading error: {str(exc)}",
            )

    def ingest_directory(
        self,
        dir_path: Union[str, Path],
        db: Session,
        recursive: bool = True,
    ) -> List[IngestionReport]:
        """Batch process an entire directory through the ingestion pipeline."""
        directory = Path(dir_path)
        if not directory.exists() or not directory.is_dir():
            raise NotADirectoryError(f"Directory not found: {directory}")

        reports: List[IngestionReport] = []
        pattern = "**/*" if recursive else "*"
        for item in directory.glob(pattern):
            if item.is_file() and item.suffix.lower() in DocumentValidator.SUPPORTED_EXTENSIONS:
                rep = self.ingest_file(item, db=db)
                reports.append(rep)

        return reports
