"""Unit tests for Day 14: Multilingual Support, Code-Switching, Entity Invariance, Normalization, and Multi-Requests."""

import pytest

from src.modules.conversation.correction import CorrectionHandler
from src.modules.conversation.entity_invariance import EntityInvarianceProtector
from src.modules.conversation.models import SupportedLanguage
from src.modules.conversation.multi_request import MultiRequestExtractor
from src.modules.conversation.multilingual import MultilingualConversationManager
from src.modules.conversation.normalizer import InputNormalizer


# --- 1. Multilingual Support Tests ---

@pytest.mark.parametrize(
    "text,expected_lang",
    [
        ("Where is my invoice for order ORD-99182?", "en"),
        ("¿Dónde está mi factura para el curso de Data Science Bootcamp?", "es"),
        ("Où est ma facture pour le cours de Data Science Bootcamp ?", "fr"),
        ("Mera invoice kahan hai Data Science Bootcamp ke liye?", "hi"),
    ],
)
def test_language_detection(text, expected_lang):
    manager = MultilingualConversationManager()
    res = manager.detect_language_and_codeswitching(text)
    assert res.primary_language == expected_lang
    assert res.confidence >= 0.50


# --- 2. Code-Switching Tests ---

def test_code_switching_hinglish():
    manager = MultilingualConversationManager()
    hinglish_text = "Mera order ORD-99182 check karo please, syllabus kab milega?"
    res = manager.detect_language_and_codeswitching(hinglish_text)

    assert res.is_code_switched is True
    assert "hi" in res.detected_languages


def test_code_switching_spanglish():
    manager = MultilingualConversationManager()
    spanglish_text = "Hola, I need help with my payment for Data Science Bootcamp, muchas gracias"
    res = manager.detect_language_and_codeswitching(spanglish_text)

    assert res.is_code_switched is True
    assert "es" in res.detected_languages


def test_consecutive_language_switching():
    manager = MultilingualConversationManager()
    turns = [
        ("Hello, can you help me with enrollment?", "en"),
        ("No puedo acceder a mi curso de Power BI Masterclass", "es"),
        ("Où puis-je télécharger mon certificat de formation ?", "fr"),
        ("Mujhe invoice chahiye mere course ka", "hi"),
    ]

    for turn_text, expected_lang in turns:
        res = manager.detect_language_and_codeswitching(turn_text)
        assert res.primary_language == expected_lang


# --- 3. Strict Entity Invariance Tests ---

def test_entity_invariance_protection_and_restoration():
    """Customer names, order IDs, dates, amounts, and product titles must remain 100% invariant."""
    sample_text = (
        "Customer John Doe placed order ORD-99182 on 2026-11-10 "
        "for Data Science Bootcamp paying ₹4,999.00. Contact: john@example.com or +91 9876543210."
    )

    protected_text, placeholders = EntityInvarianceProtector.protect_entities(sample_text)

    # Entities replaced by tokens
    assert "ORD-99182" not in protected_text
    assert "Data Science Bootcamp" not in protected_text
    assert "₹4,999.00" not in protected_text
    assert "john@example.com" not in protected_text

    # Restore entities
    restored = EntityInvarianceProtector.restore_entities(protected_text, placeholders)
    assert restored == sample_text


# --- 4. Spelling Errors and Transliterated Hinglish Normalization Tests ---

def test_spelling_error_normalization_preserves_entities():
    """Typos must be corrected without altering order IDs or product names."""
    noisy_text = "I need refudn and invoce for my pyment of order ORD-55412."
    normalized, placeholders = InputNormalizer.normalize(noisy_text)

    assert "refund" in normalized
    assert "invoice" in normalized
    assert "payment" in normalized
    assert "ORD-55412" in normalized
    assert "refudn" not in normalized


def test_transliterated_hinglish_normalization():
    """Romanized Hindi phrases are mapped to clear concepts while retaining entities."""
    hinglish_text = "Mera paise kat gaye but access nahi mil raha for Generative AI Course."
    normalized, placeholders = InputNormalizer.normalize(hinglish_text)

    assert "payment deducted" in normalized
    assert "access not granted" in normalized
    assert "Generative AI Course" in normalized


# --- 5. Multiple Requests Extraction Tests ---

def test_multi_request_extraction():
    """Composite customer messages are disaggregated into discrete actionable sub-requests."""
    composite_message = (
        "I want a refund for order ORD-12345, and also when will the certificate "
        "for Power BI Masterclass be ready?"
    )

    items = MultiRequestExtractor.extract_requests(composite_message)
    assert len(items) == 2

    req1, req2 = items[0], items[1]
    assert req1.order_id == "ORD-12345"
    assert req1.intent_category in ["refund_request", "payment_billing"]

    assert req2.product_name == "Power BI Masterclass"
    assert req2.intent_category == "certificate"


# --- 6. Corrected Information Handling Tests ---

def test_correction_order_id_replacement():
    """User correction with 'X, not Y' format extracts old and new entities."""
    text = "Actually, my order is ORD-99182, not ORD-12345."
    res = CorrectionHandler.detect_correction(text)

    assert res.has_correction is True
    assert res.field_corrected == "order_id"
    assert res.new_value == "ORD-99182"
    assert res.old_value == "ORD-12345"


def test_correction_email_statement():
    """User correcting an email address is detected and extracted."""
    text = "Wait, my email is jane.updated@example.com."
    res = CorrectionHandler.detect_correction(text)

    assert res.has_correction is True
    assert res.field_corrected == "customer_email"
    assert res.new_value == "jane.updated@example.com"


# --- 7. Low-Confidence Clarification Tests ---

def test_low_confidence_ambiguous_input_prompts_clarification():
    """Noisy or ambiguous inputs trigger low-confidence clarification prompts."""
    manager = MultilingualConversationManager(confidence_threshold=0.65)
    processed = manager.process_message("???")

    assert processed.is_low_confidence is True
    assert processed.clarification_prompt is not None
    assert "clarify" in processed.clarification_prompt or "Español" in processed.clarification_prompt


def test_end_to_end_processed_message():
    """End-to-end processing normalizes text, preserves entities, and checks multi-requests."""
    manager = MultilingualConversationManager()
    msg = "I need refudn for ORD-88771 and also my certifcate for Generative AI Course."

    res = manager.process_message(msg)

    assert res.language == "en"
    assert res.is_low_confidence is False
    assert len(res.sub_requests) == 2
    assert "refund" in res.normalized_text
    assert "certificate" in res.normalized_text
    assert "ORD-88771" in res.normalized_text
    assert "Generative AI Course" in res.normalized_text
