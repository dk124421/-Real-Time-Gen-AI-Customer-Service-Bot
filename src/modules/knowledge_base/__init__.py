"""Knowledge Base Pipeline module: Validation, deduplication, quarantine, and versioning."""

from src.modules.knowledge_base.pipeline import IngestionPipeline, IngestionReport
from src.modules.knowledge_base.quarantine import QuarantineManager
from src.modules.knowledge_base.validator import DocumentValidator, ValidationResult
from src.modules.knowledge_base.versioning import VersionManager

__all__ = [
    "DocumentValidator",
    "ValidationResult",
    "QuarantineManager",
    "VersionManager",
    "IngestionPipeline",
    "IngestionReport",
]
