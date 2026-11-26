"""Conversation parser for extracting support ticket entities and managing missing information loops."""

import re
from typing import Any, Dict, List, Optional, Union

from src.core.security import mask_sensitive_data
from src.modules.multimodal.extractor import EvidenceExtractor
from src.modules.ticketing.models import ExtractedTicketData, IssueCategory


class ConversationTicketParser:
    """Parses customer conversation exchanges to extract ticket metadata with zero hallucination."""

    # Name matching patterns
    NAME_PATTERNS = [
        re.compile(r"(?:my name is|i am|this is)\s+([A-Z][a-zA-Z]+(?:\s+[A-Z][a-zA-Z]+)+)", re.IGNORECASE),
        re.compile(r"(?:Customer(?:\s*Name)?|Name)\s*[:=]\s*([A-Z][a-zA-Z]+(?:\s+[A-Z][a-zA-Z]+)+)", re.IGNORECASE),
    ]

    INVALID_NAMES = {
        "a customer", "trying to", "having an issue", "very upset", "please help",
        "user", "admin", "nullclass", "support", "someone", "test user", "the customer"
    }

    # Email pattern
    EMAIL_PATTERN = re.compile(r"\b[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,7}\b")

    # Phone pattern (International & India formats)
    PHONE_PATTERNS = [
        re.compile(r"(?:\+91[-\s]?)?[6-9]\d{9}\b"),
        re.compile(r"(?:\+1[-\s]?)?\(?\d{3}\)?[-.\s]?\d{3}[-.\s]?\d{4}\b"),
    ]

    # Evidence attachment file patterns mentioned in messages
    ATTACHMENT_PATTERN = re.compile(r"\b([A-Za-z0-9-_]+\.(?:png|jpg|jpeg|pdf|txt|csv))\b", re.IGNORECASE)

    # Catalog of recognized products
    PRODUCT_CATALOG = [
        "Data Science Bootcamp",
        "Generative AI Course",
        "Power BI Masterclass",
        "Power BI Course",
        "Excel for Analytics",
        "Python for AI",
        "Machine Learning Bootcamp",
        "Virtual Internship",
        "Full Stack Web Development",
    ]

    # Category keyword mapping (specific categories evaluated before broad ones)
    CATEGORY_KEYWORDS = {
        IssueCategory.REFUND_REQUEST: [
            "refund", "money back", "cancel subscription", "return payment", "reimbursement"
        ],
        IssueCategory.PAYMENT_BILLING: [
            "payment", "charged", "bill", "invoice", "deducted", "upi", "card",
            "transaction", "fee", "double charged", "receipt"
        ],
        IssueCategory.ACCOUNT_ACCESS: [
            "login", "sign in", "password", "otp", "account locked", "portal access",
            "credentials", "access denied", "reset password"
        ],
        IssueCategory.CERTIFICATE: [
            "certificate", "internship certificate", "completion certificate", "lor",
            "letter of recommendation", "credential", "mark sheet"
        ],
        IssueCategory.COURSE_CONTENT: [
            "video not playing", "module locked", "assignment", "lecture", "quiz",
            "content error", "syllabus", "slides", "curriculum"
        ],
        IssueCategory.TECHNICAL_ERROR: [
            "503", "500", "404", "error", "crash", "bug", "exception", "gateway timeout",
            "server error", "not responding"
        ],
    }

    @classmethod
    def parse_conversation(
        cls,
        messages: Union[List[Dict[str, str]], List[Any], str],
        attached_evidence: Optional[List[str]] = None,
    ) -> ExtractedTicketData:
        """Parse full conversation transcript into structured ticket entities."""
        transcript_lines: List[str] = []
        user_texts: List[str] = []

        if isinstance(messages, str):
            transcript_lines = [messages]
            user_texts = [messages]
        elif isinstance(messages, list):
            for msg in messages:
                if isinstance(msg, dict):
                    role = msg.get("role", "user")
                    content = msg.get("content", "")
                    transcript_lines.append(f"{role.capitalize()}: {content}")
                    if role == "user":
                        user_texts.append(content)
                elif hasattr(msg, "role") and hasattr(msg, "content"):
                    transcript_lines.append(f"{msg.role.capitalize()}: {msg.content}")
                    if msg.role == "user":
                        user_texts.append(msg.content)
                elif isinstance(msg, str):
                    transcript_lines.append(msg)
                    user_texts.append(msg)

        full_text = "\n".join(transcript_lines)
        user_combined = "\n".join(user_texts)

        # 1. Customer Name
        customer_name = cls._extract_name(full_text)

        # 2. Contact Details (Email & Phone)
        customer_email = cls._extract_email(full_text)
        customer_phone = cls._extract_phone(full_text)

        # 3. Order ID / Invoice
        order_id = EvidenceExtractor._extract_order_id(full_text)

        # 4. Product Name
        product_name = cls._extract_product(full_text)

        # 5. Error Code
        error_code = EvidenceExtractor._extract_error_code(full_text)

        # 6. Evidence Files
        evidence_files = list(attached_evidence or [])
        for match in cls.ATTACHMENT_PATTERN.finditer(full_text):
            filename = match.group(1).strip()
            if filename not in evidence_files:
                evidence_files.append(filename)

        # 7. Issue Category & Summary
        issue_category = cls._classify_issue(user_combined)
        issue_summary = cls._synthesize_issue_summary(user_texts, full_text, error_code, issue_category)

        # 8. Mandatory Fields Evaluation
        missing_fields = []
        if not customer_name:
            missing_fields.append("customer_name")
        if not customer_email and not customer_phone:
            missing_fields.append("contact_details")
        if not issue_summary:
            missing_fields.append("issue_summary")
        if not order_id and not product_name:
            missing_fields.append("order_or_product")

        is_complete = len(missing_fields) == 0

        # 9. Formulate Clarification Prompt for Missing Info
        clarification_prompt = None
        if not is_complete:
            prompt_parts = []
            if "customer_name" in missing_fields:
                prompt_parts.append("your full name")
            if "contact_details" in missing_fields:
                prompt_parts.append("your email address or phone number")
            if "order_or_product" in missing_fields:
                prompt_parts.append("your Order ID or the Course/Product name")
            if "issue_summary" in missing_fields:
                prompt_parts.append("a brief description of the issue you are facing")

            formatted_needed = ", ".join(prompt_parts)
            clarification_prompt = (
                f"To create your support ticket and route it to the right specialist, "
                f"could you please provide: {formatted_needed}?"
            )

        return ExtractedTicketData(
            customer_name=customer_name,
            customer_email=customer_email,
            customer_phone=customer_phone,
            order_id=order_id,
            product_name=product_name,
            issue_summary=issue_summary,
            issue_category=issue_category,
            error_code=error_code,
            evidence_files=evidence_files,
            missing_mandatory_fields=missing_fields,
            is_complete=is_complete,
            clarification_prompt=clarification_prompt,
            raw_transcript=full_text,
        )

    @classmethod
    def update_with_reply(
        cls,
        current_data: ExtractedTicketData,
        customer_reply: str,
    ) -> ExtractedTicketData:
        """Merge customer's clarification response to resolve missing fields incrementally."""
        new_data = cls.parse_conversation(customer_reply)

        # Merge fields
        customer_name = current_data.customer_name or new_data.customer_name
        customer_email = current_data.customer_email or new_data.customer_email
        customer_phone = current_data.customer_phone or new_data.customer_phone
        order_id = current_data.order_id or new_data.order_id
        product_name = current_data.product_name or new_data.product_name
        error_code = current_data.error_code or new_data.error_code

        # If current issue summary is generic/missing, update with customer reply
        issue_summary = current_data.issue_summary
        if not issue_summary or len(issue_summary) < 15:
            issue_summary = new_data.issue_summary or customer_reply.strip()
        elif new_data.issue_summary and new_data.issue_summary not in issue_summary:
            issue_summary = f"{issue_summary}. Additional detail: {new_data.issue_summary}"

        # Combine evidence
        evidence_files = list(current_data.evidence_files)
        for ef in new_data.evidence_files:
            if ef not in evidence_files:
                evidence_files.append(ef)

        # Category reassessment if current is general
        issue_category = current_data.issue_category
        if issue_category == IssueCategory.GENERAL_INQUIRY and new_data.issue_category != IssueCategory.GENERAL_INQUIRY:
            issue_category = new_data.issue_category

        updated_transcript = f"{current_data.raw_transcript}\nUser: {customer_reply}"

        # Re-check mandatory completeness
        missing_fields = []
        if not customer_name:
            missing_fields.append("customer_name")
        if not customer_email and not customer_phone:
            missing_fields.append("contact_details")
        if not issue_summary:
            missing_fields.append("issue_summary")
        if not order_id and not product_name:
            missing_fields.append("order_or_product")

        is_complete = len(missing_fields) == 0

        clarification_prompt = None
        if not is_complete:
            prompt_parts = []
            if "customer_name" in missing_fields:
                prompt_parts.append("your full name")
            if "contact_details" in missing_fields:
                prompt_parts.append("your email or phone number")
            if "order_or_product" in missing_fields:
                prompt_parts.append("your Order ID or Product name")
            if "issue_summary" in missing_fields:
                prompt_parts.append("a description of your problem")

            clarification_prompt = (
                f"Thank you. We still need {', '.join(prompt_parts)} before we can submit your ticket."
            )

        return ExtractedTicketData(
            customer_name=customer_name,
            customer_email=customer_email,
            customer_phone=customer_phone,
            order_id=order_id,
            product_name=product_name,
            issue_summary=issue_summary,
            issue_category=issue_category,
            error_code=error_code,
            evidence_files=evidence_files,
            missing_mandatory_fields=missing_fields,
            is_complete=is_complete,
            clarification_prompt=clarification_prompt,
            raw_transcript=updated_transcript,
        )

    @classmethod
    def _extract_name(cls, text: str) -> Optional[str]:
        for pattern in cls.NAME_PATTERNS:
            match = pattern.search(text)
            if match:
                candidate = match.group(1).strip()
                if candidate.lower() not in cls.INVALID_NAMES and len(candidate.split()) >= 2:
                    return candidate
        return None

    @classmethod
    def _extract_email(cls, text: str) -> Optional[str]:
        match = cls.EMAIL_PATTERN.search(text)
        if match:
            return match.group(0).strip().lower()
        return None

    @classmethod
    def _extract_phone(cls, text: str) -> Optional[str]:
        for pattern in cls.PHONE_PATTERNS:
            match = pattern.search(text)
            if match:
                return match.group(0).strip()
        return None

    @classmethod
    def _extract_product(cls, text: str) -> Optional[str]:
        text_lower = text.lower()
        for prod in cls.PRODUCT_CATALOG:
            if prod.lower() in text_lower:
                return prod
        return None

    @classmethod
    def _classify_issue(cls, text: str) -> IssueCategory:
        text_lower = text.lower()
        # Evaluate categories in order of specificity
        for category, keywords in cls.CATEGORY_KEYWORDS.items():
            for kw in keywords:
                if re.search(r"\b" + re.escape(kw) + r"\b", text_lower):
                    return category
        return IssueCategory.GENERAL_INQUIRY

    @classmethod
    def _synthesize_issue_summary(
        cls,
        user_texts: List[str],
        full_text: str,
        error_code: Optional[str],
        category: IssueCategory,
    ) -> Optional[str]:
        if not user_texts and not full_text.strip():
            return None

        # Clean substantial user messages
        candidates = [t.strip() for t in user_texts if len(t.strip()) > 10]
        if candidates:
            # Use the first substantive problem statement
            first_msg = candidates[0]
            if error_code and error_code not in first_msg:
                return f"{first_msg} [Error: {error_code}]"
            return first_msg

        if error_code:
            return f"Encountered error {error_code} under {category.value.replace('_', ' ').title()}."

        if full_text.strip():
            return full_text.strip().split("\n")[0][:150]

        return None
