"""Ticketing module: parsing, generation, priority calculation, routing, SLA tracking, and de-duplication."""

from src.modules.ticketing.deduplication import (
    DeduplicationResult,
    TicketDeduplicationManager,
)
from src.modules.ticketing.generator import TicketGenerator
from src.modules.ticketing.models import (
    ExtractedTicketData,
    IssueCategory,
    TicketGenerationResult,
)
from src.modules.ticketing.parser import ConversationTicketParser
from src.modules.ticketing.priority import (
    PriorityAssessment,
    PriorityMatrix,
)
from src.modules.ticketing.routing import (
    RoutingResult,
    SkillWorkloadRouter,
    SupportAgent,
)
from src.modules.ticketing.sla import (
    BusinessCalendarSLAEngine,
    SLAStatus,
)

__all__ = [
    "ConversationTicketParser",
    "TicketGenerator",
    "ExtractedTicketData",
    "IssueCategory",
    "TicketGenerationResult",
    "PriorityMatrix",
    "PriorityAssessment",
    "SkillWorkloadRouter",
    "SupportAgent",
    "RoutingResult",
    "BusinessCalendarSLAEngine",
    "SLAStatus",
    "TicketDeduplicationManager",
    "DeduplicationResult",
]
