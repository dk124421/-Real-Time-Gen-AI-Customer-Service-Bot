"""Multimodal processing module: OCR engine, image quality, entity extraction, evidence validation, safety, and retention."""

from src.modules.multimodal.extractor import EvidenceExtractor, ExtractedEvidence
from src.modules.multimodal.image_quality import (
    ImageQualityAssessment,
    ImageQualityInspector,
)
from src.modules.multimodal.ocr_engine import OCREngine, OCRResult
from src.modules.multimodal.queue import (
    BackgroundProcessingQueue,
    BackgroundTaskJob,
    JobStatus,
)
from src.modules.multimodal.retention import (
    FileRetentionManager,
    RetentionReport,
)
from src.modules.multimodal.safety import (
    MultimodalSafetyScanner,
    SafetyCheckResult,
)
from src.modules.multimodal.validator import (
    EvidenceValidator,
    ValidationResult,
)

__all__ = [
    "ImageQualityInspector",
    "ImageQualityAssessment",
    "OCREngine",
    "OCRResult",
    "EvidenceExtractor",
    "ExtractedEvidence",
    "EvidenceValidator",
    "ValidationResult",
    "MultimodalSafetyScanner",
    "SafetyCheckResult",
    "BackgroundProcessingQueue",
    "BackgroundTaskJob",
    "JobStatus",
    "FileRetentionManager",
    "RetentionReport",
]
