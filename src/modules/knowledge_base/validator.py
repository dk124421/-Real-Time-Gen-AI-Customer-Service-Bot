"""Document validation and cryptographic checksum engine."""

import csv
from dataclasses import dataclass, field
import hashlib
import json
from pathlib import Path
from typing import Any, Dict, Optional, Union

try:
    import PyPDF2
except ImportError:
    PyPDF2 = None

from src.core.config import get_settings


@dataclass
class ValidationResult:
    """Detailed outcome of document validation."""
    is_valid: bool
    file_path: Path
    file_hash: str = ""
    file_size_bytes: int = 0
    error_type: Optional[str] = None
    error_message: Optional[str] = None
    extracted_metadata: Dict[str, Any] = field(default_factory=dict)


class DocumentValidator:
    """Validates document integrity, structure, non-emptiness, and size."""

    SUPPORTED_EXTENSIONS = {".txt", ".md", ".json", ".csv", ".pdf"}

    @classmethod
    def calculate_file_hash(cls, file_path: Path) -> str:
        """Compute SHA-256 cryptographic digest of a file."""
        sha256 = hashlib.sha256()
        with open(file_path, "rb") as f:
            while chunk := f.read(65536):
                sha256.update(chunk)
        return sha256.hexdigest()

    @classmethod
    def validate(cls, file_path: Union[str, Path]) -> ValidationResult:
        """Thoroughly validate file format, readability, and content structure."""
        path = Path(file_path)
        settings = get_settings()

        if not path.exists():
            return ValidationResult(
                is_valid=False,
                file_path=path,
                error_type="FILE_NOT_FOUND",
                error_message=f"File not found: {path}",
            )

        if not path.is_file():
            return ValidationResult(
                is_valid=False,
                file_path=path,
                error_type="NOT_A_FILE",
                error_message=f"Path is not a regular file: {path}",
            )

        # 1. Extension Check
        ext = path.suffix.lower()
        if ext not in cls.SUPPORTED_EXTENSIONS:
            return ValidationResult(
                is_valid=False,
                file_path=path,
                error_type="UNSUPPORTED_FORMAT",
                error_message=f"Unsupported file format '{ext}'. Allowed: {cls.SUPPORTED_EXTENSIONS}",
            )

        # 2. Size Check
        file_size = path.stat().st_size
        max_bytes = settings.max_file_size_mb * 1024 * 1024
        if file_size == 0:
            return ValidationResult(
                is_valid=False,
                file_path=path,
                file_size_bytes=0,
                error_type="EMPTY_FILE",
                error_message="Document is completely empty (0 bytes).",
            )
        if file_size > max_bytes:
            return ValidationResult(
                is_valid=False,
                file_path=path,
                file_size_bytes=file_size,
                error_type="FILE_TOO_LARGE",
                error_message=f"File size {file_size} bytes exceeds limit of {max_bytes} bytes.",
            )

        # 3. Hash computation
        file_hash = cls.calculate_file_hash(path)

        # 4. Format-specific Structural Integrity Validation
        try:
            extracted_meta = {}
            if ext == ".json":
                extracted_meta = cls._validate_json(path)
            elif ext == ".csv":
                extracted_meta = cls._validate_csv(path)
            elif ext in {".txt", ".md"}:
                extracted_meta = cls._validate_text(path)
            elif ext == ".pdf":
                extracted_meta = cls._validate_pdf(path)

            return ValidationResult(
                is_valid=True,
                file_path=path,
                file_hash=file_hash,
                file_size_bytes=file_size,
                extracted_metadata=extracted_meta,
            )
        except Exception as exc:
            return ValidationResult(
                is_valid=False,
                file_path=path,
                file_hash=file_hash,
                file_size_bytes=file_size,
                error_type="MALFORMED_CONTENT",
                error_message=f"Validation error: {str(exc)}",
            )

    @classmethod
    def _validate_json(cls, path: Path) -> Dict[str, Any]:
        with open(path, "r", encoding="utf-8") as f:
            data = json.load(f)
        if not data:
            raise ValueError("JSON file contains empty root structure.")
        meta = {}
        if isinstance(data, dict):
            if "metadata" in data and isinstance(data["metadata"], dict):
                meta = data["metadata"]
            if not ("content" in data or "sections" in data or "faqs" in data):
                raise ValueError("JSON must contain 'content', 'sections', or 'faqs' keys.")
        elif isinstance(data, list):
            if not data or not isinstance(data[0], dict):
                raise ValueError("JSON list must contain dictionary items.")
        return meta

    @classmethod
    def _validate_csv(cls, path: Path) -> Dict[str, Any]:
        with open(path, "r", encoding="utf-8", errors="replace") as f:
            reader = csv.reader(f)
            header = next(reader, None)
            if not header:
                raise ValueError("CSV has no header row.")
            first_row = next(reader, None)
            if not first_row:
                raise ValueError("CSV has no data rows.")
        return {"columns": header}

    @classmethod
    def _validate_text(cls, path: Path) -> Dict[str, Any]:
        text = path.read_text(encoding="utf-8", errors="replace").strip()
        if not text:
            raise ValueError("Text/Markdown file contains only whitespace.")
        return {"char_count": len(text)}

    @classmethod
    def _validate_pdf(cls, path: Path) -> Dict[str, Any]:
        if PyPDF2 is None:
            raise ValueError("PyPDF2 is not available to validate PDF files.")
        with open(path, "rb") as f:
            reader = PyPDF2.PdfReader(f)
            if len(reader.pages) == 0:
                raise ValueError("PDF contains 0 pages.")
            first_page = reader.pages[0].extract_text() or ""
        return {"page_count": len(reader.pages)}
