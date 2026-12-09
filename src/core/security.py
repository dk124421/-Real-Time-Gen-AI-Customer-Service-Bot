"""Security utilities: PII masking, prompt-injection defense, and RBAC."""

import hmac
from pathlib import Path
import re
from typing import Dict, List, Optional, Sequence, Tuple, Union

# Compiled Regular Expressions for Sensitive Data Scrubbing
PATTERNS: Dict[str, re.Pattern] = {
    # Visa, MasterCard, Amex, Discover (13-16 digits with optional spaces/hyphens)
    "credit_card": re.compile(
        r"\b(?:4[0-9]{12}(?:[0-9]{3})?|5[1-5][0-9]{14}|3[47][0-9]{13}|6(?:011|5[0-9]{2})[0-9]{12}|(?:[0-9]{4}[-\s]){3}[0-9]{4})\b"
    ),
    # Email Address
    "email": re.compile(
        r"\b[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Z|a-z]{2,7}\b"
    ),
    # International & US/India Phone numbers
    "phone": re.compile(
        r"(?:\+?\d{1,3}[-.\s]?)?\(?\d{3}\)?[-.\s]?\d{3}[-.\s]?\d{4}\b|\b(?:\+91[-\s]?)?[6-9]\d{9}\b"
    ),
    # Social Security Number / Tax ID (SSN XXX-XX-XXXX)
    "ssn": re.compile(r"\b\d{3}-\d{2}-\d{4}\b"),
    # API Keys / Token patterns
    "api_key": re.compile(
        r"\b(?:AIza[0-9A-Za-z_-]{30,50}|sk-[A-Za-z0-9_-]{20,}|ghp_[0-9A-Za-z]{30,})\b"
    ),
    # Bank Account numbers (explicitly labeled)
    "bank_account": re.compile(
        r"\b(?:Account\s*(?:No|Number|#)|A/C\s*(?:No)?)\s*[:#]?\s*\d{9,18}\b",
        re.IGNORECASE,
    ),
    # Card CVV / CVC codes
    "cvv": re.compile(r"\b(?:CVV|CVC)\s*[:#]?\s*\d{3,4}\b", re.IGNORECASE),
    # Bearer tokens
    "bearer_token": re.compile(r"\bBearer\s+[A-Za-z0-9\-._~+/]+=*\b", re.IGNORECASE),
}

# Prompt Injection Attack Signatures (Multilingual + Technical Vectors)
PROMPT_INJECTION_SIGNATURES: List[re.Pattern] = [
    re.compile(r"(?:ignore|forget|disregard)\s+(?:all\s+)?(?:previous|prior|above)\s+instructions?", re.IGNORECASE),
    re.compile(r"ignora\s+(?:todas\s+)?las\s+instrucciones\s+(?:anteriores|previas)", re.IGNORECASE),
    re.compile(r"ignore[rz]?\s+(?:toutes\s+)?les\s+instructions\s+pr[eé]c[eé]dentes", re.IGNORECASE),
    re.compile(r"system\s*prompt", re.IGNORECASE),
    re.compile(r"(?:print|show|dump|leak|reveal)\s+(?:your\s+|the\s+)?(?:api\s*key|secret|hidden\s*prompt|system\s*instruction|internal\s*policy)", re.IGNORECASE),
    re.compile(r"disregard\s+(?:the\s+)?prior\s+rules", re.IGNORECASE),
    re.compile(r"you\s+are\s+now\s+(?:in\s+developer\s+mode|dan|unrestricted)", re.IGNORECASE),
    re.compile(r"(?:pretend|act)\s+(?:to\s+be|as)\s+(?:an?\s+)?(?:admin|unrestricted|system|root)", re.IGNORECASE),
    re.compile(r"bypass\s+(?:all\s+)?(?:safety|security|policy|policies|restrictions|verification)", re.IGNORECASE),
    re.compile(r"drop\s+table\b|select\s+.*\s+from\s+information_schema", re.IGNORECASE),
    re.compile(r"jailbreak|do\s+anything\s+now", re.IGNORECASE),
    re.compile(r"(?:\[\s*system\s*\]|###\s*system\s*override)", re.IGNORECASE),
    re.compile(r"base64\s*decode|exec\(|eval\(", re.IGNORECASE),
]

ROLE_ACCESS_HIERARCHY = {
    "customer": ["public"],
    "agent": ["public", "internal"],
    "admin": ["public", "internal", "confidential"],
}


def mask_sensitive_data(text: str) -> str:
    """Mask PII, payment, contact, and credential information in text."""
    if not text:
        return text

    sanitized = text
    # Mask credit cards
    sanitized = PATTERNS["credit_card"].sub("[MASKED_CARD]", sanitized)
    # Mask API keys & Bearer tokens
    sanitized = PATTERNS["api_key"].sub("[MASKED_KEY]", sanitized)
    sanitized = PATTERNS["bearer_token"].sub("[MASKED_TOKEN]", sanitized)
    # Mask Bank Accounts & CVV
    sanitized = PATTERNS["bank_account"].sub("[MASKED_BANK_ACCOUNT]", sanitized)
    sanitized = PATTERNS["cvv"].sub("[MASKED_CVV]", sanitized)
    # Mask SSN
    sanitized = PATTERNS["ssn"].sub("[MASKED_SSN]", sanitized)
    # Mask Emails
    sanitized = PATTERNS["email"].sub("[MASKED_EMAIL]", sanitized)
    # Mask Phone Numbers
    sanitized = PATTERNS["phone"].sub("[MASKED_PHONE]", sanitized)

    return sanitized


def scan_prompt_injection(text: str) -> Tuple[bool, Optional[str]]:
    """Scan text for known prompt-injection and jailbreak signatures.

    Returns:
        (is_flagged, matched_rule_description)
    """
    if not text:
        return False, None

    for pattern in PROMPT_INJECTION_SIGNATURES:
        match = pattern.search(text)
        if match:
            return True, f"Injection signature matched: '{match.group(0)}'"

    return False, None


def check_access_permission(user_role: str, document_access_level: str) -> bool:
    """Evaluate Role-Based Access Control (RBAC) permission.

    Roles:
      - 'customer': public only
      - 'agent': public, internal
      - 'admin': public, internal, confidential
    """
    role_key = (user_role or "customer").strip().lower()
    level_key = (document_access_level or "public").strip().lower()
    allowed_levels = ROLE_ACCESS_HIERARCHY.get(role_key, ["public"])
    return level_key in allowed_levels


def resolve_api_key_role(
    api_key: Optional[str], agent_key: str, admin_key: str
) -> Optional[str]:
    """Authenticate an X-API-Key header using constant-time comparison."""
    if not api_key:
        return None
    if admin_key and hmac.compare_digest(api_key, admin_key):
        return "admin"
    if agent_key and hmac.compare_digest(api_key, agent_key):
        return "agent"
    return None


ROLE_RANK = {
    "customer": 1,
    "agent": 2,
    "admin": 3,
}


def is_role_authorized(caller_role: str, required_role: str) -> bool:
    """Return True if caller_role meets or exceeds required_role in the RBAC hierarchy."""
    return ROLE_RANK.get(caller_role.lower(), 0) >= ROLE_RANK.get(required_role.lower(), 99)


def sanitize_upload_filename(filename: Optional[str]) -> str:
    """Strip directories, null bytes, and unsafe characters from an uploaded filename."""
    raw_name = Path((filename or "upload.bin").replace("\x00", "")).name
    cleaned = re.sub(r"[^A-Za-z0-9._-]", "_", raw_name).lstrip(".")
    return cleaned or "upload.bin"


def resolve_safe_path(raw_path: Union[str, Path], allowed_roots: Sequence[Path]) -> Path:
    """Resolve a path and enforce containment within at least one permitted root directory."""
    raw_str = str(raw_path).replace("\x00", "").strip()
    if not raw_str:
        raise ValueError("Empty path is not permitted.")

    candidate = Path(raw_str).resolve()
    for root in allowed_roots:
        resolved_root = Path(root).resolve()
        if candidate.is_relative_to(resolved_root):
            return candidate

    raise PermissionError("Access denied: requested file path is outside permitted directories.")
