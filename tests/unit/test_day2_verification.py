"""Unit tests for Day 2: Submission Requirements, Dataset Topology, Documentation, and Environment."""

import os
from pathlib import Path
import pytest

BASE_DIR = Path(__file__).resolve().parent.parent.parent


def test_dataset_directory_structure():
    """Verify that all 9 required dataset directories exist."""
    required_dirs = [
        "datasets/documents",
        "datasets/product_faqs",
        "datasets/policies",
        "datasets/troubleshooting_guides",
        "datasets/sample_invoices",
        "datasets/sample_screenshots",
        "datasets/product_images",
        "datasets/multilingual_samples",
        "datasets/test_datasets",
    ]
    for rel_path in required_dirs:
        dir_path = BASE_DIR / rel_path
        assert dir_path.exists(), f"Missing required dataset directory: {rel_path}"
        assert dir_path.is_dir(), f"Path is not a directory: {rel_path}"


def test_test_directories_structure():
    """Verify that tests/unit and tests/integration exist as Python packages."""
    assert (BASE_DIR / "tests" / "unit" / "__init__.py").exists()
    assert (BASE_DIR / "tests" / "integration" / "__init__.py").exists()


def test_final_submission_checklist():
    """Verify that FINAL_SUBMISSION_CHECKLIST.md exists and contains all required verification points."""
    checklist_path = BASE_DIR / "FINAL_SUBMISSION_CHECKLIST.md"
    assert checklist_path.exists(), "FINAL_SUBMISSION_CHECKLIST.md is missing!"

    content = checklist_path.read_text(encoding="utf-8")
    assert "16 December 2026" in content, "Deadline not specified in checklist"
    assert "Module 1: Production Knowledge Base Update Pipeline" in content
    assert "Module 2: Multimodal Document, Image & OCR Processing" in content
    assert "Module 3: Automated Support Ticket Management" in content
    assert "Module 4: RAG-Based Knowledge Assistant" in content
    assert "Module 5: Multilingual Sentiment Analysis & Escalation" in content
    assert "Module 6: Multilingual Conversation & Session Lifecycle" in content
    assert "WhatsApp-active contact number entered manually" in content
    assert "Demo video duration checked (2–5 minutes recommended)" in content


def test_demo_script_and_checklist():
    """Verify that DEMO_VIDEO_SCRIPT.md and DEMO_CHECKLIST.md exist with proper scenes."""
    script_path = BASE_DIR / "DEMO_VIDEO_SCRIPT.md"
    checklist_path = BASE_DIR / "DEMO_CHECKLIST.md"
    assert script_path.exists(), "DEMO_VIDEO_SCRIPT.md is missing!"
    assert checklist_path.exists(), "DEMO_CHECKLIST.md is missing!"

    script_content = script_path.read_text(encoding="utf-8")
    assert "2–5 minutes" in script_content or "2-5 minutes" in script_content
    assert "Tanisha Soni" in script_content
    assert "Scene 1: Introduction" in script_content
    assert "Scene 2: Knowledge Base" in script_content
    assert "Scene 3: Multimodal" in script_content
    assert "Scene 4: Automated Support Ticket" in script_content
    assert "Scene 5: RAG-Based Knowledge Assistant" in script_content
    assert "Scene 6: Multilingual Sentiment" in script_content


def test_environment_libraries_importability():
    """Verify that core libraries required across the 6 modules import without errors in Python 3.13."""
    import fastapi
    import sqlalchemy
    import pydantic
    import PIL
    import rapidocr_onnxruntime

    assert fastapi.__version__ is not None
    assert sqlalchemy.__version__ is not None
    assert pydantic.__version__ is not None
    assert PIL.__version__ is not None


def test_no_exposed_secrets_in_new_files():
    """Ensure no hardcoded API keys or personal phone numbers are committed."""
    critical_files = [
        BASE_DIR / "DEMO_VIDEO_SCRIPT.md",
        BASE_DIR / "FINAL_SUBMISSION_CHECKLIST.md",
        BASE_DIR / "docs" / "EXTERNAL_CREDENTIALS_AND_PERMISSIONS.md",
        BASE_DIR / ".env.example",
    ]
    for file_path in critical_files:
        assert file_path.exists(), f"File {file_path} missing"
        content = file_path.read_text(encoding="utf-8")
        assert "AIzaSy" not in content, f"Exposed Google Key in {file_path}"
        assert "sk-" not in content or "sk-[" in content, f"Possible OpenAI key in {file_path}"
