"""Quarantine manager for isolating corrupt, malicious, or invalid documents."""

from datetime import datetime, timezone
import os
from pathlib import Path
import shutil
from typing import Optional
from sqlalchemy.orm import Session

from src.core.config import get_settings
from src.core.database import QuarantineRecord, utcnow
from src.core.telemetry import telemetry
from src.modules.knowledge_base.validator import DocumentValidator


class QuarantineManager:
    """Safely isolates rejected files and creates audit records."""

    @classmethod
    def quarantine_file(
        cls,
        file_path: Path,
        reason: str,
        details: str,
        db: Session,
    ) -> QuarantineRecord:
        """Move a rejected file to the quarantine store and log the incident."""
        settings = get_settings()
        settings.quarantine_dir.mkdir(parents=True, exist_ok=True)

        timestamp_str = datetime.now(timezone.utc).strftime("%Y%m%d_%H%M%S")
        safe_name = f"{timestamp_str}_{file_path.name}"
        quarantine_target = settings.quarantine_dir / safe_name

        file_hash = ""
        if file_path.exists() and file_path.is_file():
            try:
                file_hash = DocumentValidator.calculate_file_hash(file_path)
                shutil.copy2(file_path, quarantine_target)
            except Exception as e:
                details += f" (Copy error: {str(e)})"
                quarantine_target = None
        else:
            quarantine_target = None

        record = QuarantineRecord(
            filename=file_path.name,
            file_hash=file_hash,
            quarantine_path=str(quarantine_target) if quarantine_target else None,
            reason=reason,
            details=details,
            quarantined_at=utcnow(),
        )
        db.add(record)
        db.commit()
        db.refresh(record)

        # Log security audit event
        telemetry.log_audit_event(
            db=db,
            event_type="document_quarantined",
            severity="warning",
            details={
                "filename": file_path.name,
                "file_hash": file_hash,
                "reason": reason,
                "quarantine_path": str(quarantine_target),
            },
        )

        return record
