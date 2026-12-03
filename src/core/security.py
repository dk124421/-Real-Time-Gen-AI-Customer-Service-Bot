"""Security utilities: PII masking, prompt-injection defense, and RBAC."""

import re
from typing import Dict, List, Optional, Tuple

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
        r"\b(?:AIza[0-9A-Za-z-_]{35}|sk-[a-zA-Z0-9]{32,}|ghp_[0-9a-zA-Z]{36})\b"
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
    allowed_levels = ROLE_ACCESS_HIERARCHY.get(user_role.lower(), ["public"])
    return document_access_level.lower() in allowed_levels
