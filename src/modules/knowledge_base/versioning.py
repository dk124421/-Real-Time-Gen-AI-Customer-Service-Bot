"""Document version tracking, release tagging, and rollback management."""

from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple
from sqlalchemy.orm import Session

from src.core.database import DocumentRecord, DocumentVersion, utcnow
from src.core.telemetry import telemetry
from src.modules.knowledge_base.validator import ValidationResult


class VersionManager:
    """Manages document lifecycles, incremental version increments, and rollbacks."""

    @classmethod
    def register_document(
        cls,
        validation_result: ValidationResult,
        db: Session,
        target_version: Optional[str] = None,
    ) -> Tuple[DocumentRecord, Optional[DocumentVersion], str]:
        """Register document or new version, detecting duplicates and modifications.

        Returns:
            (document_record, document_version, action)
            where action is 'DUPLICATE', 'MODIFIED', or 'NEW'
        """
        path = validation_result.file_path
        filename = path.name
        f_hash = validation_result.file_hash
        meta = validation_result.extracted_metadata

        # 1. Exact Duplicate Hash Check
        existing_doc_by_hash = (
            db.query(DocumentRecord)
            .filter_by(file_hash=f_hash, status="active")
            .first()
        )
        if existing_doc_by_hash:
            active_ver = (
                db.query(DocumentVersion)
                .filter_by(document_id=existing_doc_by_hash.id, is_active=True)
                .first()
            )
            return existing_doc_by_hash, active_ver, "DUPLICATE"

        # 2. Check for Modified Document (Same filename, different hash)
        existing_doc_by_name = (
            db.query(DocumentRecord)
            .filter_by(filename=filename, status="active")
            .first()
        )
        if existing_doc_by_name:
            # Mark prior versions inactive
            for old_ver in existing_doc_by_name.versions:
                old_ver.is_active = False

            # Determine next version tag
            if target_version:
                new_ver_tag = target_version
            elif meta.get("version"):
                new_ver_tag = str(meta["version"])
            else:
                new_ver_tag = f"v{len(existing_doc_by_name.versions) + 1}.0"

            # Parse effective / expiry dates if present in metadata
            eff_dt = meta.get("effective_date")
            exp_dt = meta.get("expiry_date")
            if isinstance(eff_dt, str):
                eff_dt = datetime.fromisoformat(eff_dt.replace("Z", "+00:00"))
            if isinstance(exp_dt, str):
                exp_dt = datetime.fromisoformat(exp_dt.replace("Z", "+00:00"))

            new_version = DocumentVersion(
                document_id=existing_doc_by_name.id,
                version_tag=new_ver_tag,
                product=meta.get("product", "General"),
                region=meta.get("region", "Global"),
                access_level=meta.get("access_level", "public"),
                effective_date=eff_dt,
                expiry_date=exp_dt,
                is_active=True,
                content_summary=meta.get("title", filename),
                created_at=utcnow(),
            )
            db.add(new_version)

            # Update document master record
            existing_doc_by_name.file_hash = f_hash
            existing_doc_by_name.file_path = str(path.resolve())
            existing_doc_by_name.updated_at = utcnow()

            db.commit()
            db.refresh(existing_doc_by_name)
            db.refresh(new_version)

            telemetry.log_audit_event(
                db=db,
                event_type="document_modified_new_version",
                severity="info",
                details={
                    "doc_id": existing_doc_by_name.id,
                    "filename": filename,
                    "version_tag": new_ver_tag,
                    "new_hash": f_hash,
                },
            )
            return existing_doc_by_name, new_version, "MODIFIED"

        # 3. Brand New Document
        ver_tag = target_version or str(meta.get("version", "v1.0"))
        if not ver_tag.startswith("v") and "." in ver_tag:
            ver_tag = f"v{ver_tag}"

        eff_dt = meta.get("effective_date")
        exp_dt = meta.get("expiry_date")
        if isinstance(eff_dt, str):
            eff_dt = datetime.fromisoformat(eff_dt.replace("Z", "+00:00"))
        if isinstance(exp_dt, str):
            exp_dt = datetime.fromisoformat(exp_dt.replace("Z", "+00:00"))

        new_doc = DocumentRecord(
            filename=filename,
            file_path=str(path.resolve()),
            file_hash=f_hash,
            status="active",
            is_quarantined=False,
            created_at=utcnow(),
            updated_at=utcnow(),
        )
        db.add(new_doc)
        db.flush()

        initial_version = DocumentVersion(
            document_id=new_doc.id,
            version_tag=ver_tag,
            product=meta.get("product", "General"),
            region=meta.get("region", "Global"),
            access_level=meta.get("access_level", "public"),
            effective_date=eff_dt,
            expiry_date=exp_dt,
            is_active=True,
            content_summary=meta.get("title", filename),
            created_at=utcnow(),
        )
        db.add(initial_version)
        db.commit()
        db.refresh(new_doc)
        db.refresh(initial_version)

        telemetry.log_audit_event(
            db=db,
            event_type="document_created",
            severity="info",
            details={
                "doc_id": new_doc.id,
                "filename": filename,
                "version_tag": ver_tag,
                "hash": f_hash,
            },
        )
        return new_doc, initial_version, "NEW"

    @classmethod
    def rollback_to_version(
        cls,
        document_id: str,
        target_version_tag: str,
        db: Session,
    ) -> DocumentVersion:
        """Roll back a document to a specific previously released version tag."""
        doc = db.query(DocumentRecord).filter_by(id=document_id).first()
        if not doc:
            raise ValueError(f"Document not found with ID: {document_id}")

        all_versions = (
            db.query(DocumentVersion).filter_by(document_id=document_id).all()
        )
        target = None
        for v in all_versions:
            if v.version_tag == target_version_tag:
                target = v
                break

        if not target:
            available = [v.version_tag for v in all_versions]
            raise ValueError(
                f"Version '{target_version_tag}' not found for document {doc.filename}. Available: {available}"
            )

        # Deactivate all, activate target
        for v in all_versions:
            v.is_active = (v.id == target.id)

        doc.updated_at = utcnow()
        db.commit()
        db.refresh(target)

        telemetry.log_audit_event(
            db=db,
            event_type="document_rollback",
            severity="warning",
            details={
                "doc_id": doc.id,
                "filename": doc.filename,
                "rolled_back_to": target_version_tag,
            },
        )
        return target

    @classmethod
    def get_active_version(
        cls,
        document_id: str,
        db: Session,
    ) -> Optional[DocumentVersion]:
        """Fetch currently active version record for a document."""
        return (
            db.query(DocumentVersion)
            .filter_by(document_id=document_id, is_active=True)
            .first()
        )

    @classmethod
    def list_document_versions(
        cls,
        document_id: str,
        db: Session,
    ) -> List[DocumentVersion]:
        """Return all historical and active versions of a document."""
        return (
            db.query(DocumentVersion)
            .filter_by(document_id=document_id)
            .order_by(DocumentVersion.created_at.asc())
            .all()
        )
