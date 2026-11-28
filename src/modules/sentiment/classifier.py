"""Multilingual 6-class sentiment classifier supporting English, Spanish, French, and Hindi/Hinglish."""

import math
import re
from typing import Dict, List, Optional, Set, Tuple

from src.modules.sentiment.models import SentimentResult, SentimentType


class MultilingualSentimentClassifier:
    """Classifies text into positive, neutral, negative, frustrated, urgent, or sarcastic across EN, ES, FR, and HI."""

    # Sarcasm markers: high-praise keywords juxtaposed with complaint/failure keywords
    SARCASTIC_PRAISE_PATTERNS = [
        re.compile(r"\b(oh\s+)?(wonderful|brilliant|fantastic|stellar|amazing|genius|great\s+job|bravo)\b", re.IGNORECASE),
        re.compile(r"\b(qué\s+maravilla|excelente\s+servicio|genial|qué\s+bien)\b", re.IGNORECASE),
        re.compile(r"\b(quel\s+service\s+fantastique|bravo|merveilleux|formidable)\b", re.IGNORECASE),
        re.compile(r"\b(wah\s+(kya\s+baat|kya\s+service)|bahut\s+badhiya|kamaal\s+hai|shabash)\b", re.IGNORECASE),
    ]

    SARCASTIC_FAILURE_CONTEXT = [
        re.compile(r"\b(broken|crash|down|lost|charged\s+twice|failed|nothing\s+works|useless|joke)\b", re.IGNORECASE),
        re.compile(r"\b(caído|roto|no\s+funciona|perdí|cobrado\s+dos\s+veces|falla|estafa)\b", re.IGNORECASE),
        re.compile(r"\b(en\s+panne|cassé|ne\s+marche\s+pas|rien\s+ne\s+marche|perdu|inutile)\b", re.IGNORECASE),
        re.compile(r"\b(gayab|kat\s+gaye|bekar|kuch\s+nahi\s+chal\s+raha|crash\s+ho\s+gaya|kharab|lut\s+liya)\b", re.IGNORECASE),
    ]

    # Explicit sarcastic phrases
    SARCASTIC_PHRASES = [
        re.compile(r"\b(thanks\s+for\s+nothing|stellar\s+service\s+as\s+always|as\s+always\s+broken|pure\s+genius)\b", re.IGNORECASE),
        re.compile(r"\b(gracias\s+por\s+nada|un\s+aplauso\s+por\s+perder|genios\s+totales)\b", re.IGNORECASE),
        re.compile(r"\b(merci\s+pour\s+rien|comme\s+d'habitude\s+rien\s+ne\s+marche)\b", re.IGNORECASE),
        re.compile(r"\b(paise\s+le\s+liye\s+aur\s+access\s+gayab|wah\s+re\s+service)\b", re.IGNORECASE),
    ]

    # Multilingual Lexicons for 6 Classes
    LEXICONS: Dict[SentimentType, Dict[str, Set[str]]] = {
        SentimentType.URGENT: {
            "en": {
                "urgent", "urgently", "asap", "immediately", "emergency", "right now",
                "critical", "deadline", "exam today", "hurry", "time sensitive", "at once"
            },
            "es": {
                "urgente", "urgencia", "de inmediato", "inmediatamente", "ahora mismo",
                "rápido", "emergencia", "plazo hoy", "apúrate"
            },
            "fr": {
                "urgent", "urgence", "immédiatement", "tout de suite", "très urgent",
                "vite", "urgence absolue", "délai aujourd'hui", "pressé"
            },
            "hi": {
                "jaldi", "turant", "abhi", "emergency", "urgent", "jaldi karo",
                "abhi chahiye", "der ho rahi", "aaj hi", "tatkal", "fauran"
            },
        },
        SentimentType.FRUSTRATED: {
            "en": {
                "frustrated", "frustrating", "how many times", "still waiting", "nobody answers",
                "ignoring me", "ridiculous", "useless", "terrible", "fed up", "waste of time",
                "sick of", "no response", "days waiting", "horrible support", "annoying"
            },
            "es": {
                "frustrado", "frustrante", "cuántas veces", "sigo esperando", "nadie responde",
                "inútil", "harto", "pérdida de tiempo", "una vergüenza", "hastiado", "sin respuesta"
            },
            "fr": {
                "frustré", "frustrant", "combien de fois", "j'attends toujours", "personne ne répond",
                "inutile", "ras le bol", "j'en ai marre", "honteux", "perte de temps", "inadmissible"
            },
            "hi": {
                "kitni baar", "kabse", "pareshan", "koi sunta nahi", "bekar", "bakwas",
                "tang aa gaya", "dimag kharab", "dhokha", "kitna time", "koi reply nahi"
            },
        },
        SentimentType.NEGATIVE: {
            "en": {
                "disappointed", "unhappy", "poor", "bad", "issue", "problem", "broken",
                "failed", "error", "wrong", "cannot access", "not working", "difficult", "bug"
            },
            "es": {
                "decepcionado", "malo", "descontento", "problema", "error", "falló",
                "no funciona", "incorrecto", "difícil", "roto", "inconveniente"
            },
            "fr": {
                "déçu", "mauvais", "pas content", "problème", "erreur", "échoué",
                "ne marche pas", "incorrect", "difficile", "cassé", "mécontent"
            },
            "hi": {
                "kharab", "dikkat", "problem", "nahi chal raha", "galat", "fail ho gaya",
                "paise fas gaye", "dukh", "mushkil", "kamjor", "asuvidha"
            },
        },
        SentimentType.POSITIVE: {
            "en": {
                "thank you", "thanks", "great", "excellent", "awesome", "perfect",
                "resolved", "helpful", "good", "happy", "appreciate", "glad", "wonderful"
            },
            "es": {
                "gracias", "muchas gracias", "excelente", "genial", "perfecto",
                "resuelto", "útil", "bueno", "feliz", "agradecido", "maravilloso"
            },
            "fr": {
                "merci", "merci beaucoup", "excellent", "génial", "parfait",
                "résolu", "utile", "bon", "heureux", "satisfait", "formidable"
            },
            "hi": {
                "dhanyawad", "shukriya", "bahut accha", "badhiya", "shandaar",
                "solve ho gaya", "mast", "accha laga", "kripya", "helpful tha"
            },
        },
    }

    # Language markers for primary language detection
    LANGUAGE_MARKERS = {
        "es": {
            "gracias", "por", "favor", "hola", "urgente", "problema", "curso",
            "cuenta", "ayuda", "qué", "cómo", "una", "uno", "unos", "unas", "el", "la", "los", "las",
            "sigo", "esperando", "nadie", "responde", "vergüenza", "maravilla", "caído", "otra", "vez",
            "servicio", "impecable", "estoy", "tengo", "días", "muy", "ahora", "mismo", "necesito",
            "descargar", "atención", "certificado"
        },
        "fr": {
            "merci", "bonjour", "s'il", "vous", "plaît", "problème", "cours", "compte", "aide",
            "quel", "comment", "combien", "fois", "répéter", "marre", "examen", "commence",
            "dans", "une", "un", "heure", "très", "service", "fantastique", "rien", "marche",
            "comme", "d'habitude", "j'ai", "suis", "est", "c'est", "mon", "ma", "mes", "débloquez",
            "incompétence", "précieuse", "résolu", "dois", "je"
        },
        "hi": {
            "hai", "nahi", "karo", "kya", "mera", "meri", "chahiye", "dhanyawad",
            "shukriya", "jaldi", "badhiya", "ho", "gaya", "gaye", "paise", "kat",
            "kitni", "baar", "bolu", "koi", "sunta", "bekar", "bakwas", "turant",
            "wah", "gayab", "aapka", "kripya", "mujhe", "bhai", "shandaar", "liye"
        },
    }

    @classmethod
    def detect_language(cls, text: str) -> str:
        """Infer language: 'en', 'es', 'fr', or 'hi'."""
        text_lower = text.lower()

        # Check explicit Devanagari script for Hindi
        if re.search(r"[\u0900-\u097F]", text):
            return "hi"

        # Explicit punctuation clues
        if "¡" in text or "¿" in text or "ñ" in text_lower:
            return "es"

        tokens = set(re.findall(r"\b\w+\b", text_lower))
        # Add contractions / split tokens e.g. "c'est", "j'en", "d'habitude"
        for part in re.split(r"[\s\',.?!]+", text_lower):
            if part:
                tokens.add(part)

        scores = {"en": 0.5, "es": 0.0, "fr": 0.0, "hi": 0.0}
        for lang, markers in cls.LANGUAGE_MARKERS.items():
            matches = len(tokens.intersection(markers))
            if matches > 0:
                scores[lang] += matches * 1.5

        # Check lexicon keyword hits per language
        for stype, lex_dict in cls.LEXICONS.items():
            for lang_code, words in lex_dict.items():
                for kw in words:
                    if kw in text_lower:
                        scores[lang_code] = scores.get(lang_code, 0.0) + 1.2

        best_lang = max(scores, key=scores.get)
        return best_lang

    @classmethod
    def classify(cls, text: str) -> SentimentResult:
        """Analyze message text and return 6-class sentiment with confidence and intensity."""
        if not text or not text.strip():
            return SentimentResult(
                sentiment=SentimentType.NEUTRAL,
                confidence=1.0,
                scores={s.value: (1.0 if s == SentimentType.NEUTRAL else 0.0) for s in SentimentType},
                detected_language="en",
                intensity=0.0,
            )

        clean_text = text.strip()
        detected_lang = cls.detect_language(clean_text)
        lower_text = clean_text.lower()
        detected_markers: List[str] = []

        # 1. Check Sarcasm
        is_sarcastic, sarcasm_marker = cls._check_sarcasm(lower_text)
        if is_sarcastic:
            detected_markers.append(f"Sarcasm: {sarcasm_marker}")

        # 2. Compute Raw Sentiment Keyword Matches across 4 categories
        raw_scores: Dict[SentimentType, float] = {
            SentimentType.POSITIVE: 0.0,
            SentimentType.NEUTRAL: 0.1,  # Baseline neutral prior
            SentimentType.NEGATIVE: 0.0,
            SentimentType.FRUSTRATED: 0.0,
            SentimentType.URGENT: 0.0,
            SentimentType.SARCASTIC: 5.0 if is_sarcastic else 0.0,
        }

        # Check lexicons across all languages (handling mixed language / code-switching)
        for stype in [SentimentType.URGENT, SentimentType.FRUSTRATED, SentimentType.NEGATIVE, SentimentType.POSITIVE]:
            lex_dict = cls.LEXICONS.get(stype, {})
            for lang_code, words in lex_dict.items():
                for kw in words:
                    # Match whole phrase or word
                    pattern = r"\b" + re.escape(kw) + r"\b"
                    matches = list(re.finditer(pattern, lower_text))
                    if matches:
                        weight = 1.8 if len(kw.split()) > 1 else 1.2
                        raw_scores[stype] += len(matches) * weight
                        detected_markers.append(f"{stype.value}:{kw}")

        # 3. Punctuation and Capitalization Intensity
        exclamations = min(3, clean_text.count("!"))
        question_marks = min(3, clean_text.count("?"))
        words_list = clean_text.split()
        caps_words = sum(1 for w in words_list if w.isupper() and len(w) > 2)

        intensity = 1.0 + (exclamations * 0.25) + (caps_words * 0.3)
        if question_marks >= 2 and (raw_scores[SentimentType.FRUSTRATED] > 0 or raw_scores[SentimentType.NEGATIVE] > 0):
            raw_scores[SentimentType.FRUSTRATED] += 1.5

        if exclamations >= 2 and raw_scores[SentimentType.URGENT] > 0:
            raw_scores[SentimentType.URGENT] += 2.0

        # 4. Resolve Winning Sentiment Class
        # Sarcasm override if strong sarcastic pattern matched
        if is_sarcastic:
            primary_sentiment = SentimentType.SARCASTIC
        else:
            # Check highest score
            sorted_scores = sorted(raw_scores.items(), key=lambda x: x[1], reverse=True)
            top_sentiment, top_score = sorted_scores[0]
            if top_score <= 0.1:
                primary_sentiment = SentimentType.NEUTRAL
            else:
                primary_sentiment = top_sentiment

        # 5. Calibrate Confidence via Softmax Normalization
        exp_scores = {s: math.exp(score * 0.8) for s, score in raw_scores.items()}
        sum_exp = sum(exp_scores.values())
        prob_distribution = {s.value: exp_scores[s] / sum_exp for s in SentimentType}

        confidence = prob_distribution[primary_sentiment.value]
        # Boost confidence when multiple strong cues align
        if primary_sentiment != SentimentType.NEUTRAL:
            confidence = min(0.99, max(0.65, confidence * (1.0 + min(0.3, intensity * 0.1))))
        else:
            confidence = max(0.70, confidence)

        return SentimentResult(
            sentiment=primary_sentiment,
            confidence=round(confidence, 4),
            scores=prob_distribution,
            detected_language=detected_lang,
            is_sarcastic=is_sarcastic,
            intensity=round(intensity, 2),
            detected_markers=detected_markers[:8],
        )

    @classmethod
    def _check_sarcasm(cls, text: str) -> Tuple[bool, Optional[str]]:
        """Identify sarcastic irony: positive superlatives in a failure or broken context."""
        # Check explicit sarcastic phrases
        for pattern in cls.SARCASTIC_PHRASES:
            match = pattern.search(text)
            if match:
                return True, match.group(0)

        # Check positive praise + failure juxtaposition
        praise_found = None
        for pattern in cls.SARCASTIC_PRAISE_PATTERNS:
            match = pattern.search(text)
            if match:
                praise_found = match.group(0)
                break

        if praise_found:
            for pattern in cls.SARCASTIC_FAILURE_CONTEXT:
                match = pattern.search(text)
                if match:
                    return True, f"{praise_found} + {match.group(0)}"

        return False, None
