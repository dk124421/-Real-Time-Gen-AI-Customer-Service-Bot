"""Isolated multi-session lifecycle manager with 30-minute inactivity timeout and 24-hour summary restoration."""

from datetime import datetime, timedelta, timezone
import logging
import threading
from typing import Dict, List, Optional
import uuid

from sqlalchemy.orm import Session

from src.core.config import get_settings
from src.core.database import MessageRecord, SessionRecord
from src.modules.conversation.context import ContextWindowManager
from src.modules.conversation.models import (
    ProcessedMessage,
    SessionContextState,
    SessionResumeResult,
)
from src.modules.conversation.multilingual import MultilingualConversationManager
from src.modules.sentiment.classifier import MultilingualSentimentClassifier

logger = logging.getLogger(__name__)


def _ensure_utc(dt: Optional[datetime]) -> Optional[datetime]:
    """Normalize naive or aware datetimes to UTC for safe arithmetic."""
    if dt is None:
        return None
    if dt.tzinfo is None:
        return dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(timezone.utc)


class SessionManager:
    """Manages simultaneous isolated customer sessions, timeouts, and 24-hour summary continuity."""

    RESTORE_NOTIFICATIONS = {
        "en": "Welcome back! We've restored context from your earlier conversation today.",
        "es": "¡Bienvenido de nuevo! Hemos restaurado el resumen de tu conversación anterior de hoy.",
        "fr": "Bon retour ! Nous avons restauré le résumé de votre conversation précédente.",
        "hi": "Wapas swagat hai! Humne aapki pichli baatchit ka saar (summary) restore kar diya hai.",
    }

    def __init__(
        self,
        inactivity_timeout_minutes: Optional[int] = None,
        restore_window_hours: Optional[int] = None,
        min_context_messages: Optional[int] = None,
        confidence_threshold: Optional[float] = None,
        supported_languages: Optional[List[str]] = None,
    ):
        settings = get_settings()
        self.inactivity_timeout_minutes = (
            inactivity_timeout_minutes
            if inactivity_timeout_minutes is not None
            else settings.session_inactivity_timeout_minutes
        )
        self.restore_window_hours = (
            restore_window_hours
            if restore_window_hours is not None
            else settings.session_restore_window_hours
        )
        self.min_context_messages = (
            min_context_messages
            if min_context_messages is not None
            else settings.min_context_messages
        )
        self.confidence_threshold = (
            confidence_threshold
            if confidence_threshold is not None
            else settings.confidence_threshold
        )
        raw_langs = supported_languages or settings.supported_languages
        self.supported_languages = (
            [l.strip().lower() for l in raw_langs.split(",")]
            if isinstance(raw_langs, str)
            else list(raw_langs)
        )

        self.context_manager = ContextWindowManager(
            min_context_messages=self.min_context_messages
        )
        self.multilingual_manager = MultilingualConversationManager(
            confidence_threshold=self.confidence_threshold
        )

        self._sessions: Dict[str, SessionContextState] = {}
        self._customer_session_history: Dict[str, List[str]] = {}
        self._lock = threading.Lock()

    def update_configuration(
        self,
        inactivity_timeout_minutes: Optional[int] = None,
        restore_window_hours: Optional[int] = None,
        min_context_messages: Optional[int] = None,
        confidence_threshold: Optional[float] = None,
        supported_languages: Optional[List[str]] = None,
    ):
        """Update session timings, thresholds, and supported languages dynamically at runtime."""
        with self._lock:
            if inactivity_timeout_minutes is not None:
                self.inactivity_timeout_minutes = inactivity_timeout_minutes
            if restore_window_hours is not None:
                self.restore_window_hours = restore_window_hours
            if min_context_messages is not None:
                self.min_context_messages = min_context_messages
                self.context_manager = ContextWindowManager(
                    min_context_messages=min_context_messages
                )
            if confidence_threshold is not None:
                self.confidence_threshold = confidence_threshold
                self.multilingual_manager = MultilingualConversationManager(
                    confidence_threshold=confidence_threshold
                )
            if supported_languages is not None:
                self.supported_languages = [l.strip().lower() for l in supported_languages]

    def start_or_resume_session(
        self,
        customer_id: str,
        preferred_language: str = "en",
        current_time: Optional[datetime] = None,
        db_session: Optional[Session] = None,
    ) -> SessionResumeResult:
        """Start a new session, resume an active one, or restore summary if returning within 24 hours."""
        now = _ensure_utc(current_time) or datetime.now(timezone.utc)
        lang = preferred_language.lower() if preferred_language.lower() in self.supported_languages else "en"

        with self._lock:
            prior_ids = self._customer_session_history.get(customer_id, [])
            latest_prior = self._sessions.get(prior_ids[-1]) if prior_ids else None

            if latest_prior is not None:
                last_act = _ensure_utc(latest_prior.last_activity_at) or now
                elapsed_minutes = (now - last_act).total_seconds() / 60.0
                elapsed_hours = elapsed_minutes / 60.0

                # 1. Check if active and within 30-minute inactivity timeout
                if latest_prior.is_active and elapsed_minutes < self.inactivity_timeout_minutes:
                    latest_prior.last_activity_at = now
                    if db_session is not None:
                        self._sync_session_to_db(db_session, latest_prior)
                    return SessionResumeResult(
                        session=latest_prior,
                        status="RESUMED_ACTIVE",
                    )

                # Close the prior session if it timed out while still marked active
                if latest_prior.is_active and elapsed_minutes >= self.inactivity_timeout_minutes:
                    self._close_session_locked(latest_prior, ended_at=now, db_session=db_session)

                # 2. Returning within 24-hour restore window -> restore summary into new session
                if elapsed_hours <= self.restore_window_hours:
                    restored_summary = latest_prior.summary or self.context_manager.generate_summary(latest_prior)
                    new_session = self._create_session_locked(
                        customer_id=customer_id,
                        language=latest_prior.language or lang,
                        now=now,
                        restored_from_session_id=latest_prior.session_id,
                        restored_summary=restored_summary,
                        db_session=db_session,
                    )
                    # Seed context with restored summary system note
                    self.context_manager.append_turn(
                        new_session,
                        role="system",
                        content=f"Restored context from previous session: {restored_summary}",
                        language=new_session.language,
                        timestamp=now,
                    )
                    notif = self.RESTORE_NOTIFICATIONS.get(new_session.language, self.RESTORE_NOTIFICATIONS["en"])
                    return SessionResumeResult(
                        session=new_session,
                        status="RESTORED_WITH_SUMMARY",
                        restored_summary=restored_summary,
                        previous_session_id=latest_prior.session_id,
                        notification_message=notif,
                    )

                # 3. Returning beyond 24 hours -> begin completely fresh session
                fresh_session = self._create_session_locked(
                    customer_id=customer_id,
                    language=lang,
                    now=now,
                    db_session=db_session,
                )
                return SessionResumeResult(
                    session=fresh_session,
                    status="EXPIRED_NEW_SESSION",
                    previous_session_id=latest_prior.session_id,
                    notification_message="Previous session expired (>24 hours). Started a brand new conversation session.",
                )

            # Brand new customer session
            brand_new = self._create_session_locked(
                customer_id=customer_id,
                language=lang,
                now=now,
                db_session=db_session,
            )
            return SessionResumeResult(
                session=brand_new,
                status="NEW_SESSION",
            )

    def process_turn(
        self,
        session_id: str,
        user_message: str,
        current_time: Optional[datetime] = None,
        db_session: Optional[Session] = None,
    ) -> ProcessedMessage:
        """Process a customer message within its strictly isolated session context."""
        now = _ensure_utc(current_time) or datetime.now(timezone.utc)

        with self._lock:
            session = self._sessions.get(session_id)
            if session is None:
                raise KeyError(f"Session '{session_id}' not found.")

            # Enforce 30-minute inactivity expiration before accepting new turn
            last_act = _ensure_utc(session.last_activity_at) or now
            elapsed_minutes = (now - last_act).total_seconds() / 60.0
            if not session.is_active or elapsed_minutes >= self.inactivity_timeout_minutes:
                if session.is_active:
                    self._close_session_locked(session, ended_at=now, db_session=db_session)
                raise TimeoutError(
                    f"Session '{session_id}' ended due to {self.inactivity_timeout_minutes} minutes of inactivity."
                )

            # Run Day 14 multilingual processing + entity protection + corrections + multi-requests
            processed = self.multilingual_manager.process_message(user_message)
            sentiment_res = MultilingualSentimentClassifier.classify(user_message)

            # Record turn into isolated session context
            self.context_manager.append_turn(
                session=session,
                role="user",
                content=user_message,
                language=processed.language,
                timestamp=now,
                processed=processed,
                sentiment=sentiment_res.sentiment.value,
            )

            # Persist DB records if session supplied
            if db_session is not None:
                self._persist_message_to_db(
                    db_session=db_session,
                    session=session,
                    role="user",
                    content=user_message,
                    language=processed.language,
                    sentiment=sentiment_res.sentiment.value,
                    sentiment_confidence=sentiment_res.confidence,
                    created_at=now,
                )

            return processed

    def record_assistant_reply(
        self,
        session_id: str,
        reply_text: str,
        language: Optional[str] = None,
        current_time: Optional[datetime] = None,
        db_session: Optional[Session] = None,
    ):
        """Record the assistant's reply into the isolated session context."""
        now = _ensure_utc(current_time) or datetime.now(timezone.utc)
        with self._lock:
            session = self._sessions.get(session_id)
            if session is None:
                raise KeyError(f"Session '{session_id}' not found.")
            target_lang = language or session.language
            self.context_manager.append_turn(
                session=session,
                role="assistant",
                content=reply_text,
                language=target_lang,
                timestamp=now,
            )
            if db_session is not None:
                self._persist_message_to_db(
                    db_session=db_session,
                    session=session,
                    role="assistant",
                    content=reply_text,
                    language=target_lang,
                    created_at=now,
                )

    def end_session(
        self,
        session_id: str,
        current_time: Optional[datetime] = None,
        db_session: Optional[Session] = None,
    ) -> SessionContextState:
        """Explicitly close an active session and store its masked conversation summary."""
        now = _ensure_utc(current_time) or datetime.now(timezone.utc)
        with self._lock:
            session = self._sessions.get(session_id)
            if session is None:
                raise KeyError(f"Session '{session_id}' not found.")
            self._close_session_locked(session, ended_at=now, db_session=db_session)
            return session

    def expire_inactive_sessions(
        self,
        current_time: Optional[datetime] = None,
        db_session: Optional[Session] = None,
    ) -> List[str]:
        """Sweep all active sessions and close any that have been idle >= inactivity_timeout_minutes."""
        now = _ensure_utc(current_time) or datetime.now(timezone.utc)
        expired_ids: List[str] = []

        with self._lock:
            for sid, session in self._sessions.items():
                if not session.is_active:
                    continue
                last_act = _ensure_utc(session.last_activity_at) or now
                if (now - last_act) >= timedelta(minutes=self.inactivity_timeout_minutes):
                    self._close_session_locked(session, ended_at=now, db_session=db_session)
                    expired_ids.append(sid)

        return expired_ids

    def get_session(self, session_id: str) -> Optional[SessionContextState]:
        """Retrieve a session state by ID."""
        with self._lock:
            return self._sessions.get(session_id)

    def get_session_context(self, session_id: str, limit: Optional[int] = None):
        """Retrieve the isolated message history window for a session."""
        with self._lock:
            session = self._sessions.get(session_id)
            if session is None:
                return []
            return self.context_manager.get_context_window(session, limit=limit)

    def _create_session_locked(
        self,
        customer_id: str,
        language: str,
        now: datetime,
        restored_from_session_id: Optional[str] = None,
        restored_summary: Optional[str] = None,
        db_session: Optional[Session] = None,
    ) -> SessionContextState:
        session_id = str(uuid.uuid4())
        session = SessionContextState(
            session_id=session_id,
            customer_id=customer_id,
            language=language,
            is_active=True,
            summary=restored_summary,
            restored_from_session_id=restored_from_session_id,
            created_at=now,
            last_activity_at=now,
        )
        self._sessions[session_id] = session
        self._customer_session_history.setdefault(customer_id, []).append(session_id)

        if db_session is not None:
            record = SessionRecord(
                id=session_id,
                customer_id=customer_id,
                language=language,
                is_active=True,
                summary=restored_summary,
                last_activity_at=now,
                created_at=now,
            )
            db_session.add(record)
            db_session.commit()

        return session

    def _close_session_locked(
        self,
        session: SessionContextState,
        ended_at: datetime,
        db_session: Optional[Session] = None,
    ):
        session.is_active = False
        session.ended_at = ended_at
        self.context_manager.generate_summary(session)
        if db_session is not None:
            self._sync_session_to_db(db_session, session)

    @staticmethod
    def _sync_session_to_db(db_session: Session, session: SessionContextState):
        record = db_session.query(SessionRecord).filter_by(id=session.session_id).first()
        if record is not None:
            record.is_active = session.is_active
            record.language = session.language
            record.summary = session.summary
            record.last_activity_at = session.last_activity_at
            db_session.commit()

    @staticmethod
    def _persist_message_to_db(
        db_session: Session,
        session: SessionContextState,
        role: str,
        content: str,
        language: str,
        sentiment: str = "neutral",
        sentiment_confidence: float = 1.0,
        created_at: Optional[datetime] = None,
    ):
        msg_rec = MessageRecord(
            id=str(uuid.uuid4()),
            session_id=session.session_id,
            role=role,
            content=content,
            language=language,
            sentiment=sentiment,
            sentiment_confidence=sentiment_confidence,
            created_at=created_at or datetime.now(timezone.utc),
        )
        db_session.add(msg_rec)
        SessionManager._sync_session_to_db(db_session, session)
