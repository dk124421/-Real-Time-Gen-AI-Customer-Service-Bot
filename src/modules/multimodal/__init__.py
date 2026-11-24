"""Multimodal processing module: Image quality assessment, OCR engine, and evidence extraction."""

from src.modules.multimodal.extractor import EvidenceExtractor, ExtractedEvidence
from src.modules.multimodal.image_quality import (
    ImageQualityAssessment,
    ImageQualityInspector,
)
from src.modules.multimodal.ocr_engine import OCREngine, OCRResult

__all__ = [
    "ImageQualityInspector",
    "ImageQualityAssessment",
    "OCREngine",
    "OCRResult",
    "EvidenceExtractor",
    "ExtractedEvidence",
]
