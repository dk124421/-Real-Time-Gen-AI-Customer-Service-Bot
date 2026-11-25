"""File retention lifecycle manager for purging customer uploaded documents after configured retention period."""

from dataclasses import dataclass, field
from datetime import datetime, timedelta
from pathlib import Path
from typing import List, Optional, Union
import logging
import os

from src.core.config import get_settings
from src.core.security import mask_sensitive_data

logger = logging.getLogger(__name__)


@dataclass
class RetentionReport:
    """Detailed summary of the file retention purge operation."""
    total_scanned: int = 0
    files_deleted: int = 0
    files_retained: int = 0
    deleted_files: List[str] = field(default_factory=list)
    retained_files: List[str] = field(default_factory=list)
    errors: List[str] = field(default_factory=list)
    retention_cutoff: Optional[datetime] = None

    def to_dict(self):
        """Convert retention report to dictionary."""
        return {
            "total_scanned": self.total_scanned,
            "files_deleted": self.files_deleted,
            "files_retained": self.files_retained,
            "deleted_files": self.deleted_files,
            "retained_files": self.retained_files,
            "errors": self.errors,
            "retention_cutoff": self.retention_cutoff.isoformat() if self.retention_cutoff else None,
        }


class FileRetentionManager:
    """Enforces privacy and storage lifecycle by purging uploaded documents after retention period."""

    def __init__(self, retention_hours: Optional[int] = None, target_dir: Optional[Union[str, Path]] = None):
        settings = get_settings()
        self.retention_hours = retention_hours if retention_hours is not None else settings.file_retention_hours
        raw_dir = target_dir or settings.uploads_dir
        self.target_dir = Path(raw_dir)
        self.target_dir.mkdir(parents=True, exist_ok=True)

    def purge_expired_files(
        self,
        retention_hours: Optional[int] = None,
        reference_time: Optional[datetime] = None,
    ) -> RetentionReport:
        """Scan target directory and unlink all files whose age exceeds the retention threshold.

        Args:
            retention_hours: Override retention duration in hours.
            reference_time: Optional point in time for age calculation (defaults to now).
        """
        hours = retention_hours if retention_hours is not None else self.retention_hours
        now = reference_time or datetime.now()
        cutoff_time = now - timedelta(hours=hours)
        cutoff_timestamp = cutoff_time.timestamp()

        report = RetentionReport(retention_cutoff=cutoff_time)

        if not self.target_dir.exists():
            return report

        for entry in self.target_dir.iterdir():
            if entry.is_file():
                report.total_scanned += 1
                try:
                    file_mtime = entry.stat().st_mtime
                    if file_mtime < cutoff_timestamp:
                        # File is expired; delete permanently
                        entry.unlink()
                        report.files_deleted += 1
                        report.deleted_files.append(entry.name)
                        logger.info("Purged expired file: %s (mtime: %s < cutoff: %s)", entry.name, file_mtime, cutoff_timestamp)
                    else:
                        report.files_retained += 1
                        report.retained_files.append(entry.name)
                except Exception as ex:
                    err_msg = f"Failed to inspect or delete {entry.name}: {ex}"
                    logger.error(err_msg)
                    report.errors.append(mask_sensitive_data(err_msg))

        return report

    def is_file_expired(
        self,
        file_path: Union[str, Path],
        retention_hours: Optional[int] = None,
        reference_time: Optional[datetime] = None,
    ) -> bool:
        """Check if a specific file has exceeded the retention window."""
        path = Path(file_path)
        if not path.exists():
            return False

        hours = retention_hours if retention_hours is not None else self.retention_hours
        now = reference_time or datetime.now()
        cutoff_timestamp = (now - timedelta(hours=hours)).timestamp()

        return path.stat().st_mtime < cutoff_timestamp
