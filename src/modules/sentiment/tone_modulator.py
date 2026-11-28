"""Tone modulation engine: adapts response empathy and framing without altering business policies."""

from typing import Dict, Union

from src.modules.sentiment.models import (
    ConversationSentimentState,
    SentimentResult,
    SentimentType,
)


class ToneModulator:
    """Modulates conversational tone (empathy, urgency, de-escalation) while keeping underlying policy answers intact."""

    TONE_WRAPPERS: Dict[SentimentType, Dict[str, Dict[str, str]]] = {
        SentimentType.POSITIVE: {
            "en": {
                "prefix": "Thank you for reaching out! We're glad to assist you.",
                "suffix": "Please let us know if there is anything else we can help you with!",
            },
            "es": {
                "prefix": "¡Muchas gracias por contactarnos! Es un verdadero placer ayudarte.",
                "suffix": "¡Quedamos a tu entera disposición si necesitas algo más!",
            },
            "fr": {
                "prefix": "Merci beaucoup de nous avoir contactés ! C'est un réel plaisir de vous aider.",
                "suffix": "N'hésitez pas si vous avez la moindre autre question !",
            },
            "hi": {
                "prefix": "Humein sampark karne ke liye bahut dhanyawad! Aapki madad karke khushi hui.",
                "suffix": "Kripya batayein agar hum aapki kisi aur cheez mein madad kar sakein!",
            },
        },
        SentimentType.NEUTRAL: {
            "en": {
                "prefix": "Hello. Here is the relevant information regarding your request:",
                "suffix": "Feel free to ask if you have any follow-up questions.",
            },
            "es": {
                "prefix": "Hola. Aquí tienes la información correspondiente a tu consulta:",
                "suffix": "No dudes en consultar si tienes más preguntas.",
            },
            "fr": {
                "prefix": "Bonjour. Voici les informations relatives à votre demande :",
                "suffix": "N'hésitez pas à poser d'autres questions si besoin.",
            },
            "hi": {
                "prefix": "Namaste. Aapke anurodh se judi jankari nimnlikhit hai:",
                "suffix": "Agar koi aur sawal ho toh aap pooch sakte hain.",
            },
        },
        SentimentType.NEGATIVE: {
            "en": {
                "prefix": "We sincerely apologize for the inconvenience and frustration you are experiencing.",
                "suffix": "We appreciate your patience while we work to resolve this matter for you.",
            },
            "es": {
                "prefix": "Lamentamos sinceramente los inconvenientes y molestias que estás experimentando.",
                "suffix": "Agradecemos profundamente tu paciencia mientras resolvemos esta situación.",
            },
            "fr": {
                "prefix": "Nous vous présentons nos sincères excuses pour le désagrément subi.",
                "suffix": "Nous vous remercions de votre patience pendant que nous réglons ce problème.",
            },
            "hi": {
                "prefix": "Humein dil se khed hai ki aapko is asuvidha ka samna karna pada.",
                "suffix": "Is samasya ko hal karne ke dauran aapke dhairya ke liye dhanyawad.",
            },
        },
        SentimentType.FRUSTRATED: {
            "en": {
                "prefix": "We completely understand your frustration and take full ownership of this issue.",
                "suffix": "Your case is being prioritized, and we will stay with you until this is fully resolved.",
            },
            "es": {
                "prefix": "Comprendemos perfectamente tu frustración y asumimos total responsabilidad por este inconveniente.",
                "suffix": "Tu caso tiene máxima prioridad y no descansaremos hasta resolverlo por completo.",
            },
            "fr": {
                "prefix": "Nous comprenons tout à fait votre frustration et prenons cette situation très au sérieux.",
                "suffix": "Votre dossier est traité en priorité absolue jusqu'à son règlement complet.",
            },
            "hi": {
                "prefix": "Hum aapki pareshani ko poori tarah samajhte hain aur is laparwahi ki zimmedari lete hain.",
                "suffix": "Aapka case hamari prathmikta hai, aur poora samadhan hone tak hum aapke saath hain.",
            },
        },
        SentimentType.URGENT: {
            "en": {
                "prefix": "We recognize that this matter is time-sensitive and urgent.",
                "suffix": "Our team is acting on this immediately to prevent any further delay.",
            },
            "es": {
                "prefix": "Entendemos que este asunto es urgente y requiere atención inmediata.",
                "suffix": "Nuestro equipo está gestionando esto ahora mismo para evitar demoras.",
            },
            "fr": {
                "prefix": "Nous avons bien pris note de l'urgence de votre demande.",
                "suffix": "Notre équipe intervient immédiatement pour éviter tout retard.",
            },
            "hi": {
                "prefix": "Hum samajhte hain ki yeh mamla behad ahem aur tatkal hai.",
                "suffix": "Hamari team bina kisi deri ke ispar turant karwayi kar rahi hai.",
            },
        },
        SentimentType.SARCASTIC: {
            "en": {
                "prefix": "We hear you clearly, and we acknowledge that our service has not met your expectations. Let us address this directly:",
                "suffix": "We are committed to putting things right for you immediately.",
            },
            "es": {
                "prefix": "Te escuchamos con total claridad y reconocemos que no hemos cumplido con tus expectativas. Vayamos al punto:",
                "suffix": "Estamos plenamente comprometidos a solucionarlo para ti ahora mismo.",
            },
            "fr": {
                "prefix": "Nous vous entendons bien et reconnaissons que notre service n'a pas été satisfaisant. Répondons directement à votre problème :",
                "suffix": "Nous nous engageons à rectifier la situation sans délai.",
            },
            "hi": {
                "prefix": "Hum aapki baat samajh rahe hain aur maante hain ki service apeksha ke anuroop nahi rahi. Seedhe samadhan par aate hain:",
                "suffix": "Hum ise turant theek karne ke liye poori tarah pratibaddh hain.",
            },
        },
    }

    @classmethod
    def modulate_response(
        cls,
        base_response: str,
        sentiment_input: Union[SentimentType, SentimentResult, ConversationSentimentState, str],
        language: str = "en",
    ) -> str:
        """Wrap the factual policy response in an appropriate tone without modifying the core answer."""
        if not base_response or not base_response.strip():
            return ""

        # Extract sentiment type
        sentiment_type = SentimentType.NEUTRAL
        if isinstance(sentiment_input, SentimentType):
            sentiment_type = sentiment_input
        elif isinstance(sentiment_input, SentimentResult):
            sentiment_type = sentiment_input.sentiment
        elif isinstance(sentiment_input, ConversationSentimentState):
            # If conversation requires de-escalation, elevate to FRUSTRATED
            if sentiment_input.requires_deescalation and sentiment_input.current_sentiment != SentimentType.URGENT:
                sentiment_type = SentimentType.FRUSTRATED
            else:
                sentiment_type = sentiment_input.current_sentiment
        elif isinstance(sentiment_input, str):
            try:
                sentiment_type = SentimentType(sentiment_input.lower())
            except ValueError:
                sentiment_type = SentimentType.NEUTRAL

        lang = language.lower() if language.lower() in ["en", "es", "fr", "hi"] else "en"
        tone_dict = cls.TONE_WRAPPERS.get(sentiment_type, cls.TONE_WRAPPERS[SentimentType.NEUTRAL])
        lang_dict = tone_dict.get(lang, tone_dict["en"])

        prefix = lang_dict["prefix"]
        suffix = lang_dict["suffix"]

        # Ensure base policy response is strictly preserved verbatim
        return f"{prefix}\n\n{base_response.strip()}\n\n{suffix}"
