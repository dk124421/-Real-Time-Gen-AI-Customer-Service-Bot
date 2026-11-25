"""Asynchronous background processing queue for long-running multimodal and OCR tasks (>30s)."""

from concurrent.futures import ThreadPoolExecutor, TimeoutError as FutureTimeoutError
from dataclasses import dataclass, field
from datetime import datetime, timezone
from enum import Enum
from pathlib import Path
import threading
from typing import Any, Callable, Dict, List, Optional, Tuple, Union
import uuid
import logging

from src.core.config import get_settings

logger = logging.getLogger(__name__)


def _utc_now() -> datetime:
    return datetime.now(timezone.utc)


class JobStatus(str, Enum):
    """Execution status of asynchronous multimodal processing jobs."""
    PENDING = "PENDING"
    PROCESSING = "PROCESSING"
    QUEUED = "QUEUED"
    COMPLETED = "COMPLETED"
    FAILED = "FAILED"


@dataclass
class BackgroundTaskJob:
    """Represents an asynchronous or deferred processing request."""
    job_id: str
    customer_id: Optional[str] = None
    file_path: Optional[str] = None
    status: JobStatus = JobStatus.PENDING
    created_at: datetime = field(default_factory=_utc_now)
    started_at: Optional[datetime] = None
    completed_at: Optional[datetime] = None
    notification_sent: bool = False
    notification_message: Optional[str] = None
    result: Optional[Any] = None
    error: Optional[str] = None
    processing_duration_seconds: float = 0.0

    def to_dict(self) -> Dict[str, Any]:
        """Convert job representation to dictionary."""
        return {
            "job_id": self.job_id,
            "customer_id": self.customer_id,
            "file_path": self.file_path,
            "status": self.status.value,
            "created_at": self.created_at.isoformat(),
            "started_at": self.started_at.isoformat() if self.started_at else None,
            "completed_at": self.completed_at.isoformat() if self.completed_at else None,
            "notification_sent": self.notification_sent,
            "notification_message": self.notification_message,
            "error": self.error,
            "processing_duration_seconds": self.processing_duration_seconds,
        }


class BackgroundProcessingQueue:
    """Manages synchronous and background processing for requests exceeding the 30-second SLA limit."""

    def __init__(self, default_timeout_seconds: Optional[float] = None, max_workers: int = 4):
        settings = get_settings()
        self.default_timeout_seconds = (
            default_timeout_seconds
            if default_timeout_seconds is not None
            else float(settings.async_processing_threshold_seconds)
        )
        self.executor = ThreadPoolExecutor(max_workers=max_workers)
        self._jobs: Dict[str, BackgroundTaskJob] = {}
        self._lock = threading.Lock()

    def submit_and_wait(
        self,
        task_fn: Callable[..., Any],
        *args: Any,
        customer_id: Optional[str] = None,
        file_path: Optional[Union[str, Path]] = None,
        timeout_seconds: Optional[float] = None,
        **kwargs: Any,
    ) -> Tuple[Optional[Any], BackgroundTaskJob]:
        """Execute task synchronously up to timeout; if it exceeds timeout, defer to background queue and notify customer."""
        timeout = timeout_seconds if timeout_seconds is not None else self.default_timeout_seconds
        job_id = f"JOB-{uuid.uuid4().hex[:8].upper()}"
        file_str = str(file_path) if file_path else None

        job = BackgroundTaskJob(
            job_id=job_id,
            customer_id=customer_id,
            file_path=file_str,
            status=JobStatus.PROCESSING,
            started_at=_utc_now(),
        )

        with self._lock:
            self._jobs[job_id] = job

        # Wrapper function to track execution time and capture results in background
        def _wrapper():
            start_t = _utc_now()
            try:
                res = task_fn(*args, **kwargs)
                end_t = _utc_now()
                with self._lock:
                    job.result = res
                    job.status = JobStatus.COMPLETED
                    job.completed_at = end_t
                    job.processing_duration_seconds = (end_t - start_t).total_seconds()
                return res
            except Exception as ex:
                end_t = _utc_now()
                with self._lock:
                    job.error = str(ex)
                    job.status = JobStatus.FAILED
                    job.completed_at = end_t
                    job.processing_duration_seconds = (end_t - start_t).total_seconds()
                logger.error("Job %s failed during async processing: %s", job_id, ex)
                raise

        future = self.executor.submit(_wrapper)

        try:
            # Wait up to the SLA threshold (e.g., 30s)
            result = future.result(timeout=timeout)
            return result, job

        except FutureTimeoutError:
            # Request exceeded SLA threshold: transition to background queue and notify customer
            with self._lock:
                job.status = JobStatus.QUEUED
                job.notification_sent = True
                job.notification_message = (
                    f"Your document processing is taking longer than {int(timeout)} seconds. "
                    f"We have moved your request to our background queue (Job ID: {job.job_id}). "
                    "We will notify you immediately once your results are ready."
                )

            logger.info(
                "Task exceeded %ss timeout. Deferred to background queue: %s for customer %s",
                timeout,
                job_id,
                customer_id,
            )
            return None, job

    def get_job(self, job_id: str) -> Optional[BackgroundTaskJob]:
        """Retrieve job record by ID."""
        with self._lock:
            return self._jobs.get(job_id)

    def list_jobs(
        self,
        customer_id: Optional[str] = None,
        status: Optional[JobStatus] = None,
    ) -> List[BackgroundTaskJob]:
        """List active and historical jobs with optional filtering."""
        with self._lock:
            jobs = list(self._jobs.values())

        if customer_id:
            jobs = [j for j in jobs if j.customer_id == customer_id]
        if status:
            jobs = [j for j in jobs if j.status == status]

        return sorted(jobs, key=lambda x: x.created_at, reverse=True)

    def shutdown(self, wait: bool = False):
        """Cleanly terminate thread pool."""
        self.executor.shutdown(wait=wait)
