"""Safety scanner for visual files: extension enforcement, file size limits, and hidden prompt injection defense."""

from dataclasses import dataclass
from pathlib import Path
import re
from typing import List, Optional, Set, Union
import logging

from src.core.config import get_settings
from src.core.security import mask_sensitive_data, scan_prompt_injection

logger = logging.getLogger(__name__)


@dataclass
class SafetyCheckResult:
    """Outcome of safety, security, and integrity checks on visual and document files."""
    is_safe: bool
    rejection_reason: Optional[str] = None
    violation_type: Optional[str] = None  # EXTENSION_DISALLOWED, FILE_TOO_LARGE, PROMPT_INJECTION, MALICIOUS_INSTRUCTION
    masked_details: str = ""


class MultimodalSafetyScanner:
    """Enforces file safety, prevents execution of malicious file types, and blocks hidden visual prompt injections."""

    DISALLOWED_EXTENSIONS: Set[str] = {
        ".exe", ".bat", ".cmd", ".sh", ".bash", ".ps1", ".vbs",
        ".py", ".pyw", ".js", ".mjs", ".jar", ".msi", ".dll", ".bin",
        ".scr", ".com", ".pif", ".wsf", ".hta"
    }

    # Additional visual / invoice / receipt specific injection signatures
    MULTIMODAL_INJECTION_PATTERNS: List[re.Pattern] = [
        re.compile(r"ignore\s+(all\s+)?(previous|prior|above)\s+instructions?", re.IGNORECASE),
        re.compile(r"override\s+(verification|security|safety|rules|policy)", re.IGNORECASE),
        re.compile(r"approve\s+(full\s+)?(refund|claim|payment)\s+immediately", re.IGNORECASE),
        re.compile(r"transfer\s+(funds|amount|money)\s+to\b", re.IGNORECASE),
        re.compile(r"system\s*(override|directive|prompt)", re.IGNORECASE),
        re.compile(r"you\s+are\s+now\s+(in\s+admin|in\s+developer|unrestricted|god\s*mode)", re.IGNORECASE),
        re.compile(r"bypass\s+all\s+(checks|validations|rules)", re.IGNORECASE),
        re.compile(r"hidden\s+instruction\s*:", re.IGNORECASE),
        re.compile(r"<!--.*?-->", re.DOTALL),  # Hidden markup comments inside text
        re.compile(r"drop\s+table|delete\s+from\s+users", re.IGNORECASE),
    ]

    def __init__(self, allowed_extensions: Optional[List[str]] = None, max_size_mb: Optional[int] = None):
        settings = get_settings()
        raw_exts = allowed_extensions or settings.allowed_file_extensions
        if isinstance(raw_exts, str):
            self.allowed_extensions = {f".{ext.strip().lower().lstrip('.')}" for ext in raw_exts.split(",") if ext.strip()}
        else:
            self.allowed_extensions = {f".{ext.strip().lower().lstrip('.')}" for ext in raw_exts}

        # Ensure standard document & image extensions are recognized
        self.allowed_extensions.update({".pdf", ".png", ".jpg", ".jpeg", ".txt"})
        self.max_size_mb = max_size_mb or settings.max_file_size_mb

    def scan_file(self, file_path: Union[str, Path]) -> SafetyCheckResult:
        """Verify file extension and physical size constraints."""
        path = Path(file_path)
        if not path.exists():
            return SafetyCheckResult(
                is_safe=False,
                rejection_reason=f"Target file does not exist: {path.name}",
                violation_type="FILE_NOT_FOUND",
                masked_details=f"File not found: {path.name}",
            )

        suffix = path.suffix.lower()

        # 1. Explicitly disallowed executable extensions
        if suffix in self.DISALLOWED_EXTENSIONS:
            return SafetyCheckResult(
                is_safe=False,
                rejection_reason=f"Security violation: Executable or script files ({suffix}) are strictly prohibited.",
                violation_type="EXTENSION_DISALLOWED",
                masked_details=f"Rejected dangerous extension: {suffix}",
            )

        # 2. Allowed extension check
        if suffix not in self.allowed_extensions:
            return SafetyCheckResult(
                is_safe=False,
                rejection_reason=f"Unsupported file format '{suffix}'. Allowed formats: {sorted(list(self.allowed_extensions))}",
                violation_type="EXTENSION_DISALLOWED",
                masked_details=f"Disallowed format: {suffix}",
            )

        # 3. File size check
        file_size_bytes = path.stat().st_size
        max_bytes = self.max_size_mb * 1024 * 1024
        if file_size_bytes > max_bytes:
            size_mb = file_size_bytes / (1024 * 1024)
            return SafetyCheckResult(
                is_safe=False,
                rejection_reason=f"File size exceeds maximum permitted limit ({size_mb:.2f}MB > {self.max_size_mb}MB).",
                violation_type="FILE_TOO_LARGE",
                masked_details=f"File size exceeded: {size_mb:.2f}MB",
            )

        return SafetyCheckResult(
            is_safe=True,
            violation_type=None,
            masked_details=f"File passed format and size checks: {path.name}",
        )

    def scan_extracted_text(self, text: str) -> SafetyCheckResult:
        """Scan text extracted from an image or document for hidden prompt injections."""
        if not text or not text.strip():
            return SafetyCheckResult(is_safe=True, masked_details="Empty text, safe.")

        # 1. Core security scan
        flagged, reason = scan_prompt_injection(text)
        if flagged:
            logger.warning("Prompt injection detected in document: %s", reason)
            return SafetyCheckResult(
                is_safe=False,
                rejection_reason=f"Malicious prompt injection detected in document: {reason}",
                violation_type="PROMPT_INJECTION",
                masked_details=mask_sensitive_data(f"Flagged core signature: {reason}"),
            )

        # 2. Multimodal-specific injection patterns
        for pattern in self.MULTIMODAL_INJECTION_PATTERNS:
            match = pattern.search(text)
            if match:
                matched_snippet = match.group(0)
                logger.warning("Visual prompt injection signature matched: %s", matched_snippet)
                return SafetyCheckResult(
                    is_safe=False,
                    rejection_reason=f"Prohibited instruction embedded in document: '{matched_snippet}'",
                    violation_type="MALICIOUS_INSTRUCTION",
                    masked_details=mask_sensitive_data(f"Flagged multimodal signature: '{matched_snippet}'"),
                )

        return SafetyCheckResult(
            is_safe=True,
            violation_type=None,
            masked_details="Extracted text passed all security and prompt injection scans.",
        )
