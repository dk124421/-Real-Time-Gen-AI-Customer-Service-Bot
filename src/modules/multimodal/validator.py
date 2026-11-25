"""Evidence validation and cross-checking engine comparing customer claims against OCR evidence."""

from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional
import logging

from src.core.security import mask_sensitive_data
from src.modules.multimodal.extractor import EvidenceExtractor, ExtractedEvidence

logger = logging.getLogger(__name__)


@dataclass
class ValidationResult:
    """Outcome of validating and cross-checking customer claims against extracted evidence."""
    is_valid: bool
    has_conflict: bool
    conflicts: List[str] = field(default_factory=list)
    missing_fields: List[str] = field(default_factory=list)
    request_reupload: bool = False
    clarification_prompt: Optional[str] = None
    image_evidence: Optional[ExtractedEvidence] = None
    customer_evidence: Optional[ExtractedEvidence] = None
    masked_summary: str = ""

    def to_dict(self) -> Dict[str, Any]:
        """Convert validation result to dictionary."""
        return {
            "is_valid": self.is_valid,
            "has_conflict": self.has_conflict,
            "conflicts": self.conflicts,
            "missing_fields": self.missing_fields,
            "request_reupload": self.request_reupload,
            "clarification_prompt": self.clarification_prompt,
            "masked_summary": self.masked_summary,
        }


class EvidenceValidator:
    """Validates and cross-checks OCR extracted evidence against customer message claims."""

    @classmethod
    def validate_and_cross_check(
        cls,
        customer_message: str,
        image_evidence: ExtractedEvidence,
        required_fields: Optional[List[str]] = None,
    ) -> ValidationResult:
        """Cross-check customer statements against visual/document evidence.

        Zero-hallucination guarantee:
        - Never fabricates missing fields.
        - Flags low-quality/blurry documents and requests re-upload.
        - Identifies discrepancies between message and invoice.
        """
        # Parse entities from customer message text
        customer_evidence = EvidenceExtractor.extract_from_text(customer_message)

        conflicts: List[str] = []
        request_reupload = False
        missing_fields: List[str] = []

        # 1. Quality & Readability Check
        if image_evidence.is_low_quality:
            request_reupload = True
            conflicts.append(
                f"Low image quality detected: {image_evidence.quality_warning or 'Image is blurry or illegible.'}"
            )

        # 2. Cross-check Order ID
        if customer_evidence.order_id and image_evidence.order_id:
            cust_ord = customer_evidence.order_id.strip().upper()
            img_ord = image_evidence.order_id.strip().upper()
            if cust_ord != img_ord:
                conflicts.append(
                    f"Order ID mismatch: customer stated '{customer_evidence.order_id}', but document shows '{image_evidence.order_id}'."
                )

        # 3. Cross-check Amount
        if customer_evidence.amount is not None and image_evidence.amount is not None:
            if abs(customer_evidence.amount - image_evidence.amount) > 0.01:
                conflicts.append(
                    f"Amount mismatch: customer stated {customer_evidence.amount}, but document shows {image_evidence.amount}."
                )

        # 4. Cross-check Product Information
        if customer_evidence.product_info and image_evidence.product_info:
            cust_prod = customer_evidence.product_info.strip().lower()
            img_prod = image_evidence.product_info.strip().lower()
            if cust_prod != img_prod:
                conflicts.append(
                    f"Product mismatch: customer stated '{customer_evidence.product_info}', but document shows '{image_evidence.product_info}'."
                )

        # 5. Cross-check Date
        if customer_evidence.date and image_evidence.date:
            if customer_evidence.date != image_evidence.date:
                conflicts.append(
                    f"Date mismatch: customer stated '{customer_evidence.date}', but document shows '{image_evidence.date}'."
                )

        # 6. Check Required Fields (Zero-hallucination)
        target_required = required_fields or []
        for req in target_required:
            has_in_cust = getattr(customer_evidence, req, None) is not None
            has_in_img = getattr(image_evidence, req, None) is not None
            if not has_in_cust and not has_in_img:
                missing_fields.append(req)

        has_conflict = len(conflicts) > 0
        is_valid = (not has_conflict) and (not request_reupload) and (len(missing_fields) == 0)

        # 7. Formulate Customer Clarification Prompt
        clarification_prompt = None
        if request_reupload:
            clarification_prompt = (
                "The uploaded document or screenshot is blurry or low resolution. "
                "Could you please upload a clearer or higher-resolution copy?"
            )
        elif has_conflict:
            conflict_summary = " ".join(conflicts)
            clarification_prompt = (
                f"We noticed a discrepancy in your submission: {conflict_summary} "
                "Could you please clarify this detail or upload the correct supporting document?"
            )
        elif missing_fields:
            formatted_missing = ", ".join([f.replace("_", " ").title() for f in missing_fields])
            clarification_prompt = (
                f"We could not locate mandatory information ({formatted_missing}) in your message or document. "
                "Please provide this detail to proceed."
            )

        # 8. Create Masked Summary for Audit Logging
        raw_summary = (
            f"Validation Status: is_valid={is_valid}, has_conflict={has_conflict}. "
            f"Customer Order ID: {customer_evidence.order_id or 'None'}, Image Order ID: {image_evidence.order_id or 'None'}. "
            f"Customer Amount: {customer_evidence.amount or 'None'}, Image Amount: {image_evidence.amount or 'None'}. "
            f"Conflicts: {conflicts}. Missing: {missing_fields}."
        )
        masked_summary = mask_sensitive_data(raw_summary)

        return ValidationResult(
            is_valid=is_valid,
            has_conflict=has_conflict,
            conflicts=conflicts,
            missing_fields=missing_fields,
            request_reupload=request_reupload,
            clarification_prompt=clarification_prompt,
            image_evidence=image_evidence,
            customer_evidence=customer_evidence,
            masked_summary=masked_summary,
        )
