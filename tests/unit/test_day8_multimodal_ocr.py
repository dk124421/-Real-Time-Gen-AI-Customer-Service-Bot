"""Unit tests for Day 8: Image Quality, OCR Engine, Evidence Extraction, and Zero Hallucination."""

from pathlib import Path
import pytest
from PIL import Image, ImageDraw, ImageFilter
import numpy as np

from src.modules.multimodal.extractor import EvidenceExtractor, ExtractedEvidence
from src.modules.multimodal.image_quality import ImageQualityInspector
from src.modules.multimodal.ocr_engine import OCREngine

BASE_DIR = Path(__file__).resolve().parent.parent.parent


@pytest.fixture
def test_images(tmp_path):
    """Generate sample sharp and blurry test images."""
    # 1. Sharp high-contrast text image
    sharp_path = tmp_path / "sharp_invoice.png"
    img_sharp = Image.new("RGB", (400, 300), color=(255, 255, 255))
    draw = ImageDraw.Draw(img_sharp)
    for i in range(10, 280, 20):
        draw.line([(10, i), (390, i)], fill=(0, 0, 0), width=3)
    img_sharp.save(sharp_path)

    # 2. Heavy gaussian blurred image
    blurry_path = tmp_path / "blurry_invoice.png"
    img_blurry = img_sharp.filter(ImageFilter.GaussianBlur(radius=15))
    img_blurry.save(blurry_path)

    # 3. Tiny low-resolution thumbnail
    tiny_path = tmp_path / "tiny.png"
    img_tiny = Image.new("RGB", (50, 50), color=(200, 200, 200))
    img_tiny.save(tiny_path)

    return {"sharp": sharp_path, "blurry": blurry_path, "tiny": tiny_path}


# --- 1. Image Quality Inspector Tests ---
def test_image_quality_sharp_image(test_images):
    res = ImageQualityInspector.assess_image(test_images["sharp"], blur_threshold=30.0)
    assert res.is_low_quality is False
    assert res.blur_score > 30.0
    assert res.width == 400
    assert res.height == 300
    assert res.rejection_reason is None


def test_image_quality_blurry_image_rejected(test_images):
    res = ImageQualityInspector.assess_image(test_images["blurry"], blur_threshold=50.0)
    assert res.is_low_quality is True
    assert res.rejection_reason == "IMAGE_TOO_BLURRY"
    assert "blurry or illegible" in res.clarification_message


def test_image_quality_low_resolution_rejected(test_images):
    res = ImageQualityInspector.assess_image(test_images["tiny"])
    assert res.is_low_quality is True
    assert res.rejection_reason == "RESOLUTION_TOO_LOW"
    assert "too small to read clearly" in res.clarification_message


def test_image_quality_file_not_found(tmp_path):
    res = ImageQualityInspector.assess_image(tmp_path / "missing.png")
    assert res.is_low_quality is True
    assert res.rejection_reason == "FILE_NOT_FOUND"


# --- 2. Evidence Extractor & Zero Hallucination Tests ---
def test_extract_invoice_entities():
    sample_text = (
        "TAX INVOICE\n"
        "Invoice Number: ORD-99182\n"
        "Date: 2026-11-10\n"
        "Customer: Jane Doe\n"
        "Product: Data Science Bootcamp\n"
        "Total Amount: ₹4,999.00\n"
        "Status: Paid"
    )
    evidence = EvidenceExtractor.extract_from_text(sample_text)

    assert evidence.order_id == "ORD-99182"
    assert evidence.date == "2026-11-10"
    assert evidence.amount == 4999.00
    assert evidence.currency == "INR"
    assert evidence.product_info == "Data Science Bootcamp"
    assert evidence.error_code is None
    assert "error_code" in evidence.missing_fields


def test_extract_screenshot_error_dialog():
    sample_text = (
        "Fatal Connection Error Encountered\n"
        "Error Code: ERR-503-GATEWAY\n"
        "Date: 2026-11-12\n"
        "Product: Generative AI Course\n"
        "Please restart system."
    )
    evidence = EvidenceExtractor.extract_from_text(sample_text)

    assert evidence.error_code == "ERR-503-GATEWAY"
    assert evidence.date == "2026-11-12"
    assert evidence.product_info == "Generative AI Course"
    assert evidence.order_id is None
    assert evidence.amount is None
    assert "order_id" in evidence.missing_fields
    assert "amount" in evidence.missing_fields


def test_zero_hallucination_guarantee():
    """Missing fields MUST remain None and never be fabricated."""
    minimal_text = "Hello, I want to ask a question."
    evidence = EvidenceExtractor.extract_from_text(minimal_text)

    assert evidence.order_id is None
    assert evidence.date is None
    assert evidence.amount is None
    assert evidence.currency is None
    assert evidence.product_info is None
    assert evidence.error_code is None
    assert len(evidence.missing_fields) == 5


def test_empty_text_extraction():
    evidence = EvidenceExtractor.extract_from_text("")
    assert evidence.confidence == 0.0
    assert len(evidence.missing_fields) == 5
    assert evidence.order_id is None


# --- 3. OCR Engine Tests ---
def test_ocr_engine_text_document():
    fixture_path = BASE_DIR / "datasets" / "sample_invoices" / "sample_invoice_ORD99182.txt"
    ocr = OCREngine()
    res = ocr.extract_text(fixture_path)
    assert res.confidence == 1.0
    assert "ORD-99182" in res.text
    assert "4,999.00" in res.text

    evidence = EvidenceExtractor.extract_from_text(res.text)
    assert evidence.order_id == "ORD-99182"
    assert evidence.amount == 4999.00


def test_ocr_engine_screenshot_fixture():
    fixture_path = BASE_DIR / "datasets" / "sample_screenshots" / "error_dialog_503.txt"
    ocr = OCREngine()
    res = ocr.extract_text(fixture_path)
    assert "ERR-503-GATEWAY" in res.text

    evidence = EvidenceExtractor.extract_from_text(res.text)
    assert evidence.error_code == "ERR-503-GATEWAY"
    assert evidence.product_info == "Generative AI Course"
