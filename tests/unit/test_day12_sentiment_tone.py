"""Unit tests for Day 12: Multilingual 6-Class Sentiment Analysis, History Tracking, and Policy-Safe Tone Modulation."""

import json
from pathlib import Path
import pytest

from src.modules.sentiment.classifier import MultilingualSentimentClassifier
from src.modules.sentiment.history import SentimentHistoryTracker
from src.modules.sentiment.models import SentimentType
from src.modules.sentiment.tone_modulator import ToneModulator

BASE_DIR = Path(__file__).resolve().parent.parent.parent


# --- 1. English 6-Class Sentiment Classification Tests ---

def test_classify_positive_en():
    res = MultilingualSentimentClassifier.classify("Thank you so much, the tutorial was great and helpful!")
    assert res.sentiment == SentimentType.POSITIVE
    assert res.confidence >= 0.65


def test_classify_neutral_en():
    res = MultilingualSentimentClassifier.classify("What is the policy for certificate download?")
    assert res.sentiment == SentimentType.NEUTRAL
    assert res.confidence >= 0.65


def test_classify_negative_en():
    res = MultilingualSentimentClassifier.classify("I am disappointed with the course quality, it is poor.")
    assert res.sentiment == SentimentType.NEGATIVE


def test_classify_frustrated_en():
    res = MultilingualSentimentClassifier.classify("How many times do I have to ask? Nobody answers, this is ridiculous!")
    assert res.sentiment == SentimentType.FRUSTRATED


def test_classify_urgent_en():
    res = MultilingualSentimentClassifier.classify("URGENT! My exam is today in 1 hour, please help immediately!")
    assert res.sentiment == SentimentType.URGENT
    assert res.intensity > 1.0


def test_classify_sarcastic_en():
    res = MultilingualSentimentClassifier.classify("Oh wonderful, another broken link, stellar service as always!")
    assert res.sentiment == SentimentType.SARCASTIC
    assert res.is_sarcastic is True


# --- 2. Multilingual Sentiment Classification Tests ---

@pytest.mark.parametrize(
    "text,expected_lang,expected_sentiment",
    [
        # Spanish
        ("¡Muchas gracias! El soporte técnico fue excelente.", "es", SentimentType.POSITIVE),
        ("¡Es muy urgente! Necesito descargar mi certificado ahora mismo.", "es", SentimentType.URGENT),
        ("Sigo esperando y nadie responde, una vergüenza.", "es", SentimentType.FRUSTRATED),
        ("Qué maravilla, otra vez caído el portal, un servicio impecable.", "es", SentimentType.SARCASTIC),
        # French
        ("Merci beaucoup pour votre aide, problème résolu !", "fr", SentimentType.POSITIVE),
        ("C'est très urgent, mon examen commence dans une heure !", "fr", SentimentType.URGENT),
        ("Combien de fois dois-je le répéter ? J'en ai marre !", "fr", SentimentType.FRUSTRATED),
        ("Quel service fantastique, rien ne marche comme d'habitude.", "fr", SentimentType.SARCASTIC),
        # Hindi / Hinglish
        ("Bahut badhiya support mila, dhanyawad aapka!", "hi", SentimentType.POSITIVE),
        ("Jaldi karo, turant abhi chahiye emergency hai!", "hi", SentimentType.URGENT),
        ("Kitni baar bolu, koi sunta hi nahi, bekar support!", "hi", SentimentType.FRUSTRATED),
        ("Wah kya service hai, paise le liye aur access gayab!", "hi", SentimentType.SARCASTIC),
    ],
)
def test_multilingual_sentiment_samples(text, expected_lang, expected_sentiment):
    res = MultilingualSentimentClassifier.classify(text)
    assert res.sentiment == expected_sentiment
    assert res.detected_language == expected_lang


def test_annotated_multilingual_dataset_file():
    """Verify that all samples in the multilingual dataset JSON file parse correctly."""
    dataset_file = BASE_DIR / "datasets" / "multilingual_samples" / "sentiment_en_es_fr_hi.json"
    assert dataset_file.exists()
    data = json.loads(dataset_file.read_text(encoding="utf-8"))

    for sample in data["samples"]:
        res = MultilingualSentimentClassifier.classify(sample["text"])
        expected_type = SentimentType(sample["sentiment"])
        assert res.sentiment == expected_type


# --- 3. Conversation History and Trajectory Tests ---

def test_conversation_history_trajectory():
    tracker = SentimentHistoryTracker(max_consecutive_negative=2)

    tracker.add_message("Hello, how do I access my course?")  # Neutral
    tracker.add_message("The video link is not working.")  # Negative
    tracker.add_message("Still waiting, nobody answers, this is ridiculous!")  # Frustrated

    state = tracker.get_state()
    assert state.trajectory == [
        SentimentType.NEUTRAL,
        SentimentType.NEGATIVE,
        SentimentType.FRUSTRATED,
    ]
    assert state.current_sentiment == SentimentType.FRUSTRATED
    assert state.consecutive_negative_count == 2
    assert state.requires_deescalation is True


def test_conversation_recovery_resets_consecutive_negatives():
    tracker = SentimentHistoryTracker(max_consecutive_negative=2)

    tracker.add_message("I am disappointed with this service.")  # Negative
    tracker.add_message("Thank you for resolving it so quickly!")  # Positive

    state = tracker.get_state()
    assert state.current_sentiment == SentimentType.POSITIVE
    assert state.consecutive_negative_count == 0
    assert state.requires_deescalation is False


# --- 4. Policy-Safe Tone Modulation Tests ---

def test_tone_modulator_preserves_policy_verbatim():
    """The underlying business policy statement MUST be preserved 100% verbatim."""
    policy_text = (
        "Per Section 4.2 of the Academic Policy, full refunds are permitted within 7 days "
        "of course enrollment. Order ORD-99182 is eligible for a full refund of ₹4,999.00."
    )

    # Modulate across all 6 sentiment states
    for sentiment in SentimentType:
        modulated = ToneModulator.modulate_response(policy_text, sentiment, language="en")
        assert policy_text in modulated
        assert len(modulated) > len(policy_text)


def test_tone_modulator_frustrated_deescalation():
    base_answer = "Your refund request has been initiated under ticket TICK-20261128-A1B2."
    modulated = ToneModulator.modulate_response(base_answer, SentimentType.FRUSTRATED, language="en")

    assert "understand your frustration" in modulated
    assert "take full ownership" in modulated
    assert base_answer in modulated


def test_tone_modulator_urgent_framing():
    base_answer = "Password reset link sent to your registered email."
    modulated = ToneModulator.modulate_response(base_answer, SentimentType.URGENT, language="en")

    assert "time-sensitive" in modulated or "immediately" in modulated
    assert base_answer in modulated


def test_tone_modulator_sarcastic_framing():
    base_answer = "Your access to Generative AI Course has been restored."
    modulated = ToneModulator.modulate_response(base_answer, SentimentType.SARCASTIC, language="en")

    assert "We hear you clearly" in modulated
    assert base_answer in modulated


def test_tone_modulator_multilingual_preservation():
    """Verify Spanish, French, and Hindi tone framing preserve base text."""
    base_answer = "Code d'accès: AI-2026. Valide pour 24 heures."

    # French modulation
    fr_res = ToneModulator.modulate_response(base_answer, SentimentType.NEGATIVE, language="fr")
    assert "désagrément" in fr_res
    assert base_answer in fr_res

    # Spanish modulation
    es_answer = "Código de acceso: AI-2026."
    es_res = ToneModulator.modulate_response(es_answer, SentimentType.POSITIVE, language="es")
    assert "¡Muchas gracias por contactarnos!" in es_res
    assert es_answer in es_res

    # Hindi modulation
    hi_answer = "Aapka ticket number TICK-99 hai."
    hi_res = ToneModulator.modulate_response(hi_answer, SentimentType.URGENT, language="hi")
    assert "tatkal" in hi_res or "zaroori" in hi_res
    assert hi_answer in hi_res
