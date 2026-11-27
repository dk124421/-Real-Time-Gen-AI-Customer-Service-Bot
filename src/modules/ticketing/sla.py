"""Business calendar SLA engine excluding weekends and holidays with 75% warning and breach auto-escalation."""

from dataclasses import dataclass
from datetime import date, datetime, time, timedelta
from typing import List, Optional, Set, Union
import logging

from src.core.config import get_settings

logger = logging.getLogger(__name__)


@dataclass
class SLAStatus:
    """Detailed SLA tracking status at a given point in time."""
    sla_hours: float
    deadline: datetime
    elapsed_business_hours: float
    remaining_business_hours: float
    consumption_ratio: float  # e.g. 0.75 for 75% consumed
    is_warned: bool
    is_breached: bool
    should_escalate: bool
    status_summary: str


class BusinessCalendarSLAEngine:
    """Calculates SLA deadlines and status by strictly excluding configured weekends and holidays."""

    def __init__(
        self,
        business_hours_start: Optional[str] = None,
        business_hours_end: Optional[str] = None,
        business_days: Optional[List[int]] = None,
        holidays: Optional[Union[List[str], Set[str]]] = None,
        warning_threshold: Optional[float] = None,
    ):
        settings = get_settings()
        self.hours_start_str = business_hours_start or settings.business_hours_start
        self.hours_end_str = business_hours_end or settings.business_hours_end
        self.business_days = business_days if business_days is not None else settings.business_days
        raw_holidays = holidays if holidays is not None else settings.configured_holidays
        self.holidays: Set[str] = set(raw_holidays) if isinstance(raw_holidays, (list, set)) else set()
        self.warning_threshold = warning_threshold if warning_threshold is not None else settings.sla_warning_threshold

        self._parse_working_hours()

    def _parse_working_hours(self):
        start_p = [int(p) for p in self.hours_start_str.split(":")]
        end_p = [int(p) for p in self.hours_end_str.split(":")]
        self.t_start = time(start_p[0], start_p[1])
        self.t_end = time(end_p[0], end_p[1])
        # Daily business seconds
        dt_dummy = date(2026, 1, 1)
        self.daily_seconds = (datetime.combine(dt_dummy, self.t_end) - datetime.combine(dt_dummy, self.t_start)).total_seconds()

    def is_working_day(self, d: date) -> bool:
        """Check if date is an active business day and not a configured holiday."""
        if d.weekday() not in self.business_days:
            return False
        date_str = d.strftime("%Y-%m-%d")
        if date_str in self.holidays:
            return False
        return True

    def calculate_deadline(self, start_time: datetime, sla_hours: float) -> datetime:
        """Calculate the exact datetime deadline by accumulating business seconds forward."""
        remaining_seconds = sla_hours * 3600.0
        cursor = start_time

        while remaining_seconds > 0.001:
            # 1. If not a working day, advance to next day at business_hours_start
            if not self.is_working_day(cursor.date()):
                next_day = cursor.date() + timedelta(days=1)
                cursor = datetime.combine(next_day, self.t_start)
                continue

            # 2. If before business hours, advance to start of business day
            if cursor.time() < self.t_start:
                cursor = datetime.combine(cursor.date(), self.t_start)
                continue

            # 3. If at or after business hours, advance to next day at business_hours_start
            if cursor.time() >= self.t_end:
                next_day = cursor.date() + timedelta(days=1)
                cursor = datetime.combine(next_day, self.t_start)
                continue

            # 4. Cursor is within business hours on a working day
            day_end_dt = datetime.combine(cursor.date(), self.t_end)
            available_seconds = (day_end_dt - cursor).total_seconds()

            if remaining_seconds <= available_seconds:
                cursor = cursor + timedelta(seconds=remaining_seconds)
                remaining_seconds = 0.0
                break
            else:
                remaining_seconds -= available_seconds
                next_day = cursor.date() + timedelta(days=1)
                cursor = datetime.combine(next_day, self.t_start)

        return cursor

    def calculate_elapsed_business_hours(self, start_time: datetime, end_time: datetime) -> float:
        """Calculate the total business hours elapsed between start_time and end_time."""
        if end_time <= start_time:
            return 0.0

        accumulated_seconds = 0.0
        cursor = start_time

        while cursor < end_time:
            if not self.is_working_day(cursor.date()):
                next_day = cursor.date() + timedelta(days=1)
                cursor = datetime.combine(next_day, self.t_start)
                continue

            if cursor.time() < self.t_start:
                cursor = datetime.combine(cursor.date(), self.t_start)
                continue

            if cursor.time() >= self.t_end:
                next_day = cursor.date() + timedelta(days=1)
                cursor = datetime.combine(next_day, self.t_start)
                continue

            # Cursor is within business hours on a working day
            day_end_dt = datetime.combine(cursor.date(), self.t_end)
            step_end = min(day_end_dt, end_time)
            accumulated_seconds += (step_end - cursor).total_seconds()

            if step_end == end_time:
                break
            else:
                next_day = cursor.date() + timedelta(days=1)
                cursor = datetime.combine(next_day, self.t_start)

        return round(accumulated_seconds / 3600.0, 4)

    def check_sla_status(
        self,
        start_time: datetime,
        current_time: datetime,
        sla_hours: float,
        deadline: Optional[datetime] = None,
    ) -> SLAStatus:
        """Evaluate SLA consumption, 75% warning threshold, and breach auto-escalation."""
        actual_deadline = deadline or self.calculate_deadline(start_time, sla_hours)
        elapsed = self.calculate_elapsed_business_hours(start_time, current_time)
        remaining = max(0.0, round(sla_hours - elapsed, 4))
        ratio = round(elapsed / sla_hours, 4) if sla_hours > 0 else 1.0

        is_breached = (current_time >= actual_deadline) or (ratio >= 1.0)
        is_warned = (ratio >= self.warning_threshold) or is_breached
        should_escalate = is_breached

        if is_breached:
            status_summary = f"SLA BREACHED: {elapsed:.2f}h elapsed >= target {sla_hours:.2f}h. Immediate escalation required."
        elif is_warned:
            status_summary = f"SLA WARNING: {ratio * 100:.1f}% consumed (>= {self.warning_threshold * 100:.0f}% threshold). Approaching breach."
        else:
            status_summary = f"SLA HEALTHY: {ratio * 100:.1f}% consumed. {remaining:.2f} business hours remaining."

        return SLAStatus(
            sla_hours=sla_hours,
            deadline=actual_deadline,
            elapsed_business_hours=elapsed,
            remaining_business_hours=remaining,
            consumption_ratio=ratio,
            is_warned=is_warned,
            is_breached=is_breached,
            should_escalate=should_escalate,
            status_summary=status_summary,
        )

    def update_sla_conditions(
        self,
        warning_threshold: Optional[float] = None,
        holidays: Optional[List[str]] = None,
        business_hours_start: Optional[str] = None,
        business_hours_end: Optional[str] = None,
        business_days: Optional[List[int]] = None,
    ):
        """Dynamically update SLA configuration at runtime (supports evaluation testing)."""
        if warning_threshold is not None:
            self.warning_threshold = warning_threshold
        if holidays is not None:
            self.holidays = set(holidays)
        if business_hours_start is not None:
            self.hours_start_str = business_hours_start
        if business_hours_end is not None:
            self.hours_end_str = business_hours_end
        if business_days is not None:
            self.business_days = business_days

        self._parse_working_hours()
        logger.info("Updated SLA conditions: warning=%s, holidays=%s", self.warning_threshold, self.holidays)
