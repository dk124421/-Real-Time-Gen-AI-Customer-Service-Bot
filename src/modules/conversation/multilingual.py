"""Multilingual conversation orchestrator: code-switching, low-confidence clarification, and unified processing."""

import re
from typing import Dict, List, Optional, Tuple

from src.core.config import get_settings
from src.modules.conversation.correction import CorrectionHandler
from src.modules.conversation.entity_invariance import EntityInvarianceProtector
from src.modules.conversation.models import (
    LanguageDetectionResult,
    ProcessedMessage,
    SupportedLanguage,
)
from src.modules.conversation.multi_request import MultiRequestExtractor
from src.modules.conversation.normalizer import InputNormalizer
from src.modules.sentiment.classifier import MultilingualSentimentClassifier


class MultilingualConversationManager:
    """Orchestrates multilingual conversation analysis, code-switching detection, and entity preservation."""

    CLARIFICATION_PROMPTS = {
        "en": "We want to ensure we assist you accurately. Could you please clarify your request, or let us know if you prefer English, Español, Français, or हिंदी?",
        "es": "¿Podrías aclarar un poco más tu solicitud? También puedes indicarnos si prefieres atención en English, Español, Français o हिंदी.",
        "fr": "Pourriez-vous préciser votre demande afin que nous puissions vous aider au mieux ? Vous pouvez aussi choisir : English, Español, Français ou हिंदी.",
        "hi": "Humein behtar samajhne ke liye kripya apna sawal thoda aur spasht karein, ya apni bhasha chunein: English, Español, Français, ya हिंदी.",
    }

    LANGUAGE_MARKERS = {
        "en": {
            "the", "is", "in", "and", "to", "for", "of", "with", "my", "your", "i",
            "need", "help", "order", "please", "check", "syllabus", "payment",
            "course", "where", "how", "what", "can", "you", "access",
            "invoice", "hello", "hi"
        },
        "es": {
            "el", "la", "los", "las", "un", "una", "de", "en", "y", "que", "es",
            "por", "para", "con", "no", "se", "su", "al", "sigo", "esperando",
            "nadie", "responde", "vergüenza", "harto", "gracias", "favor", "hola",
            "urgente", "problema", "curso", "cuenta", "ayuda", "qué", "cómo", "maravilla",
            "muchas", "dónde", "está", "factura", "puedo", "acceder", "mi"
        },
        "fr": {
            "le", "la", "les", "un", "une", "des", "du", "de", "en", "et", "que",
            "est", "pour", "dans", "ce", "c'est", "très", "mon", "ma", "mes", "je",
            "ne", "pas", "combien", "fois", "marre", "j'en", "merci", "bonjour",
            "s'il", "vous", "plaît", "problème", "cours", "compte", "aide", "quel",
            "comment", "où", "facture", "commande", "puis", "télécharger"
        },
        "hi": {
            "hai", "hain", "nahi", "karo", "kya", "mera", "meri", "mere", "chahiye",
            "dhanyawad", "shukriya", "jaldi", "badhiya", "ho", "gaya", "gayi", "bhai",
            "kuch", "kar", "raha", "rahi", "bolu", "sunta", "bekar", "bakwas", "kab",
            "milega", "kahan", "liye", "paise", "mujhe", "ka", "ki", "ke", "ko", "se",
            "mein", "par", "bhi", "tha", "thi", "the", "aapka", "aapki", "aur", "bataye"
        },
    }

    def __init__(self, confidence_threshold: Optional[float] = None):
        settings = get_settings()
        self.confidence_threshold = (
            confidence_threshold
            if confidence_threshold is not None
            else settings.confidence_threshold
        )

    def detect_language_and_codeswitching(self, text: str) -> LanguageDetectionResult:
        """Analyze text to determine primary language, code-switching, and confidence."""
        if not text or not text.strip():
            return LanguageDetectionResult(
                primary_language="en",
                confidence=1.0,
                is_code_switched=False,
                detected_languages=["en"],
                is_low_confidence=False,
            )

        clean_text = text.strip()
        text_lower = clean_text.lower()

        # Check explicit script markers
        if re.search(r"[\u0900-\u097F]", clean_text):
            return LanguageDetectionResult(
                primary_language="hi",
                confidence=0.98,
                is_code_switched=False,
                detected_languages=["hi"],
                is_low_confidence=False,
            )

        # Tokenize and score languages using lexicons and markers
        tokens = set(re.findall(r"\b\w+\b", text_lower))
        lang_counts: Dict[str, float] = {"en": 0.0, "es": 0.0, "fr": 0.0, "hi": 0.0}

        for lang, markers in self.LANGUAGE_MARKERS.items():
            overlap = len(tokens.intersection(markers))
            if overlap > 0:
                lang_counts[lang] += overlap * 2.0

        # Lexicon cues
        for stype, lex_dict in MultilingualSentimentClassifier.LEXICONS.items():
            for lang_code, words in lex_dict.items():
                for kw in words:
                    if kw in text_lower:
                        lang_counts[lang_code] += 1.5

        # Punctuation indicators
        if "¡" in clean_text or "¿" in clean_text:
            lang_counts["es"] += 3.0

        total_weight = sum(lang_counts.values())
        if total_weight == 0:
            distribution = {"en": 1.0, "es": 0.0, "fr": 0.0, "hi": 0.0}
        else:
            distribution = {k: round(v / total_weight, 4) for k, v in lang_counts.items()}

        # Determine languages with significant representation (>15%)
        active_langs = [k for k, v in distribution.items() if v >= 0.15]
        is_code_switched = len(active_langs) >= 2

        primary_lang = max(distribution, key=distribution.get)
        confidence = distribution[primary_lang]

        # In code-switched phrases, calibrate confidence to combined dominant pair
        if is_code_switched:
            top_two_sum = sum(sorted(distribution.values(), reverse=True)[:2])
            confidence = min(0.95, top_two_sum)

        # Check low confidence condition
        is_low_conf = confidence < self.confidence_threshold and not is_code_switched

        return LanguageDetectionResult(
            primary_language=primary_lang,
            confidence=round(confidence, 4),
            is_code_switched=is_code_switched,
            detected_languages=active_langs,
            language_distribution=distribution,
            is_low_confidence=is_low_conf,
        )

    def process_message(self, message: str) -> ProcessedMessage:
        """Process incoming customer message end-to-end with entity invariance and intent clarification."""
        if not message or not message.strip():
            return ProcessedMessage(
                original_text="",
                normalized_text="",
                language="en",
                language_confidence=1.0,
                is_code_switched=False,
                is_low_confidence=True,
                clarification_prompt=self.CLARIFICATION_PROMPTS["en"],
            )

        original_text = message.strip()

        # 1. Normalize typos and Hinglish while protecting entities
        normalized_text, preserved_entities = InputNormalizer.normalize(original_text)

        # 2. Detect Language and Code-Switching
        lang_res = self.detect_language_and_codeswitching(original_text)

        # 3. Detect Customer Corrections (e.g. "Actually order ORD-99182, not ORD-12345")
        correction = CorrectionHandler.detect_correction(original_text)

        # 4. Extract Multi-Requests (if multiple questions in single message)
        sub_requests = MultiRequestExtractor.extract_requests(normalized_text)

        # 5. Evaluate Intent Confidence
        # In noisy, ambiguous, or extremely short inputs without actionable entities
        has_entities = bool(preserved_entities)
        has_sub_requests = len(sub_requests) > 0
        is_too_short = len(normalized_text.split()) < 2 and not has_entities

        intent_confidence = 0.90
        if is_too_short:
            intent_confidence = 0.40
        elif not has_entities and not has_sub_requests:
            intent_confidence = 0.60

        is_low_conf = lang_res.is_low_confidence or (intent_confidence < self.confidence_threshold)

        # 6. Formulate Clarification Prompt if Confidence is Low
        clarification_prompt = None
        if is_low_conf:
            target_lang = lang_res.primary_language if lang_res.primary_language in self.CLARIFICATION_PROMPTS else "en"
            clarification_prompt = self.CLARIFICATION_PROMPTS[target_lang]

        return ProcessedMessage(
            original_text=original_text,
            normalized_text=normalized_text,
            language=lang_res.primary_language,
            language_confidence=lang_res.confidence,
            is_code_switched=lang_res.is_code_switched,
            is_low_confidence=is_low_conf,
            clarification_prompt=clarification_prompt,
            preserved_entities=preserved_entities,
            sub_requests=sub_requests,
            correction=correction,
            intent_confidence=intent_confidence,
        )
