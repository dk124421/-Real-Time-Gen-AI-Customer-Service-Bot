"""Update scheduling, retry backoff (15, 30, 60 min), and maintenance window gatekeeper."""

from dataclasses import dataclass
from datetime import datetime, time, timedelta, timezone
from typing import Any, Dict, List, Optional, Tuple
from sqlalchemy.orm import Session

from src.core.config import get_settings
from src.core.telemetry import telemetry


@dataclass
class RetrySchedule:
    """State of a scheduled retry attempt."""
    job_id: str
    current_attempt: int
    max_attempts: int
    delay_minutes: int
    scheduled_at: datetime
    status: str  # RETRY_SCHEDULED, EXHAUSTED
    message: str


class UpdateScheduler:
    """Orchestrates scheduled update retries and maintenance window enforcement."""

    DEFAULT_RETRY_INTERVALS = [15, 30, 60]

    def __init__(self, retry_intervals: Optional[List[int]] = None):
        settings = get_settings()
        self.retry_intervals = (
            retry_intervals
            if retry_intervals is not None
            else settings.retry_intervals_minutes
        )

    def schedule_retry(
        self,
        job_id: str,
        current_attempt: int,
        error_message: str,
        db: Session,
    ) -> RetrySchedule:
        """Calculate and record retry intervals after an update failure (15, 30, 60 minutes)."""
        now = datetime.now(timezone.utc)
        max_attempts = len(self.retry_intervals)

        if current_attempt < max_attempts:
            delay = self.retry_intervals[current_attempt]
            scheduled_time = now + timedelta(minutes=delay)
            schedule = RetrySchedule(
                job_id=job_id,
                current_attempt=current_attempt + 1,
                max_attempts=max_attempts,
                delay_minutes=delay,
                scheduled_at=scheduled_time,
                status="RETRY_SCHEDULED",
                message=f"Update failed ({error_message}). Retry {current_attempt + 1}/{max_attempts} scheduled in {delay} minutes.",
            )
            telemetry.log_audit_event(
                db=db,
                event_type="update_retry_scheduled",
                severity="warning",
                details={
                    "job_id": job_id,
                    "attempt": current_attempt + 1,
                    "delay_minutes": delay,
                    "scheduled_at": scheduled_time.isoformat(),
                    "error": error_message,
                },
            )
            return schedule
        else:
            schedule = RetrySchedule(
                job_id=job_id,
                current_attempt=current_attempt,
                max_attempts=max_attempts,
                delay_minutes=0,
                scheduled_at=now,
                status="EXHAUSTED",
                message=f"Update failed ({error_message}). All {max_attempts} retries (15, 30, 60 min) exhausted.",
            )
            telemetry.log_audit_event(
                db=db,
                event_type="update_retries_exhausted",
                severity="error",
                details={
                    "job_id": job_id,
                    "max_attempts": max_attempts,
                    "error": error_message,
                },
            )
            return schedule

    @classmethod
    def check_maintenance_window_gate(
        cls,
        simulate_window: bool = False,
        check_time: Optional[time] = None,
    ) -> Tuple[bool, str]:
        """Verify whether an update can be activated at the current time.

        Updates can only be activated during the maintenance window (e.g. 02:00-04:00).
        """
        if simulate_window:
            return True, "SIMULATED_MAINTENANCE_WINDOW_ACTIVE"

        settings = get_settings()
        is_in_window = settings.is_within_maintenance_window(check_time)
        if is_in_window:
            return True, "MAINTENANCE_WINDOW_OPEN"
        else:
            return False, (
                f"Activation rejected: outside maintenance window "
                f"({settings.maintenance_window_start} - {settings.maintenance_window_end}). "
                f"Update remains staged."
            )
