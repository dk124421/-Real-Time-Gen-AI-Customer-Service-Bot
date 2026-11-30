"""Text normalizer: spelling correction, Hinglish transliteration normalization, and noisy text cleanup."""

import re
from typing import Dict, Tuple

from src.modules.conversation.entity_invariance import EntityInvarianceProtector


class InputNormalizer:
    """Corrects common customer spelling errors and maps Romanized transliterated inputs while ensuring entity invariance."""

    # Common customer typos dictionary across English, Spanish, and French
    TYPO_CORRECTIONS: Dict[str, str] = {
        "refudn": "refund",
        "refnd": "refund",
        "rfund": "refund",
        "invoce": "invoice",
        "invoic": "invoice",
        "invice": "invoice",
        "pasword": "password",
        "passwrd": "password",
        "paswrd": "password",
        "cerificate": "certificate",
        "certifcate": "certificate",
        "certifict": "certificate",
        "pyment": "payment",
        "pymnt": "payment",
        "vedio": "video",
        "vdeo": "video",
        "acount": "account",
        "accout": "account",
        "coursee": "course",
        "sylabus": "syllabus",
        # Spanish typos
        "reembolzo": "reembolso",
        "facturaa": "factura",
        "cuetna": "cuenta",
        # French typos
        "remboursemnt": "remboursement",
        "connextion": "connexion",
        "comppte": "compte",
    }

    # Transliterated Hindi / Hinglish normalization mapping
    HINGLISH_TRANSLITERATION_MAP: Dict[str, str] = {
        r"\bpaise\s+kat\s+(gaye|gye|gya)\b": "payment deducted",
        r"\bnahi\s+chal\s+raha\b": "not working",
        r"\bni\s+chal\s+raha\b": "not working",
        r"\baccess\s+nahi\s+mil\s+raha\b": "access not granted",
        r"\bmadad\s+chahiye\b": "need help",
        r"\bkab\s+(milega|aayega)\b": "when will it arrive",
        r"\bdo\s+baar\b": "twice",
        r"\bdobara\b": "again",
        r"\bgalti\s+se\b": "by mistake",
        r"\bshuru\s+kab\b": "when does it start",
        r"\bdownload\s+nahi\s+ho\s+raha\b": "download failing",
    }

    @classmethod
    def normalize(cls, text: str) -> Tuple[str, Dict[str, str]]:
        """Normalize typos and transliterations while strictly safeguarding entities.

        Returns:
            (normalized_text, preserved_entities)
        """
        if not text or not text.strip():
            return "", {}

        # 1. Protect all entities (Names, Order IDs, Products, Dates, Amounts)
        protected_text, placeholders = EntityInvarianceProtector.protect_entities(text.strip())

        # 2. Apply Transliterated Hinglish normalizations on protected text
        processed_text = protected_text
        for pattern, replacement in cls.HINGLISH_TRANSLITERATION_MAP.items():
            processed_text = re.sub(pattern, replacement, processed_text, flags=re.IGNORECASE)

        # 3. Apply Typo Spelling Corrections on word tokens
        def typo_replace(match):
            word = match.group(0)
            # Do not touch entity tokens
            if "__ENTITY_" in word:
                return word
            lower_w = word.lower()
            if lower_w in cls.TYPO_CORRECTIONS:
                corrected = cls.TYPO_CORRECTIONS[lower_w]
                return corrected.capitalize() if word.istitle() else corrected
            return word

        processed_text = re.sub(r"\b[A-Za-z]+\b", typo_replace, processed_text)

        # 4. Restore preserved entities
        final_text = EntityInvarianceProtector.restore_entities(processed_text, placeholders)

        return final_text, placeholders
