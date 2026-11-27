"""Skill- and workload-based routing engine with agent availability and business hours handling."""

from dataclasses import dataclass, field
from datetime import datetime
from typing import Dict, List, Optional
import logging

from src.core.config import get_settings
from src.modules.ticketing.models import IssueCategory

logger = logging.getLogger(__name__)


@dataclass
class SupportAgent:
    """Agent profile with specialization, availability, and active workload."""
    agent_id: str
    name: str
    team: str
    skills: List[str] = field(default_factory=list)
    is_available: bool = True
    current_active_tickets: int = 0
    max_capacity: int = 5


@dataclass
class RoutingResult:
    """Outcome of ticket routing decision."""
    assigned_agent_id: Optional[str] = None
    assigned_agent_name: Optional[str] = None
    routed_team: str = "general_support"
    is_after_hours: bool = False
    status: str = "ASSIGNED"  # "ASSIGNED", "QUEUED_UNAVAILABLE", "AFTER_HOURS_ON_CALL", "SCHEDULED_NEXT_BUSINESS_DAY"
    routing_note: str = ""


class SkillWorkloadRouter:
    """Routes support tickets to optimal agents based on skills, workload, and business hours."""

    DEFAULT_TEAM_SKILLS = {
        "billing_support": ["billing", "refund", "payment", "invoice", "upi", "card"],
        "technical_support": ["technical", "error", "crash", "503", "bug", "portal", "api"],
        "accounts_support": ["account", "login", "password", "otp", "credentials"],
        "academic_support": ["course", "content", "video", "assignment", "quiz", "lecture"],
        "operations_support": ["certificate", "internship", "lor", "credential"],
        "general_support": ["general", "inquiry", "help"],
    }

    CATEGORY_TO_TEAM = {
        IssueCategory.PAYMENT_BILLING: "billing_support",
        IssueCategory.REFUND_REQUEST: "billing_support",
        IssueCategory.ACCOUNT_ACCESS: "accounts_support",
        IssueCategory.TECHNICAL_ERROR: "technical_support",
        IssueCategory.COURSE_CONTENT: "academic_support",
        IssueCategory.CERTIFICATE: "operations_support",
        IssueCategory.GENERAL_INQUIRY: "general_support",
    }

    def __init__(self, agents: Optional[List[SupportAgent]] = None):
        self.agents: Dict[str, SupportAgent] = {}
        if agents:
            for agent in agents:
                self.agents[agent.agent_id] = agent

    def register_agent(self, agent: SupportAgent):
        """Add or update an agent in the active roster."""
        self.agents[agent.agent_id] = agent

    def route_ticket(
        self,
        category: IssueCategory,
        priority: str = "P3",
        required_skills: Optional[List[str]] = None,
        submission_time: Optional[datetime] = None,
    ) -> RoutingResult:
        """Route a support ticket based on team specialization, skills, workload, and business hours."""
        settings = get_settings()
        check_time = submission_time or datetime.now()
        is_business_hours = settings.is_within_business_hours(check_time)
        target_team = self.CATEGORY_TO_TEAM.get(category, "general_support")

        # 1. Handle After-Hours Submissions
        if not is_business_hours:
            if priority == "P1":
                # Critical after-hours tickets enter on-call emergency queue
                return RoutingResult(
                    assigned_agent_id=None,
                    routed_team="on_call_queue",
                    is_after_hours=True,
                    status="AFTER_HOURS_ON_CALL",
                    routing_note="Ticket submitted outside business hours. Critical P1 routed to on-call queue.",
                )
            else:
                # Normal tickets scheduled for the next working business day
                return RoutingResult(
                    assigned_agent_id=None,
                    routed_team=target_team,
                    is_after_hours=True,
                    status="SCHEDULED_NEXT_BUSINESS_DAY",
                    routing_note=f"Submitted after hours. Scheduled for {target_team} on next working day.",
                )

        # 2. Find Qualified, Available Agents
        target_skills = [s.lower() for s in (required_skills or self.DEFAULT_TEAM_SKILLS.get(target_team, []))]

        candidate_agents = []
        for agent in self.agents.values():
            if not agent.is_available:
                continue
            if agent.current_active_tickets >= agent.max_capacity:
                continue

            # Check matching team or skills
            is_team_match = agent.team.lower() == target_team.lower()
            agent_skills = [s.lower() for s in agent.skills]
            skill_match_count = sum(1 for s in target_skills if s in agent_skills)

            if is_team_match or skill_match_count > 0:
                candidate_agents.append((agent, skill_match_count))

        # 3. Workload Balancing
        if candidate_agents:
            # Sort by highest skill match, then lowest current workload
            candidate_agents.sort(key=lambda item: (-item[1], item[0].current_active_tickets))
            selected_agent, _ = candidate_agents[0]
            selected_agent.current_active_tickets += 1

            return RoutingResult(
                assigned_agent_id=selected_agent.agent_id,
                assigned_agent_name=selected_agent.name,
                routed_team=selected_agent.team,
                is_after_hours=False,
                status="ASSIGNED",
                routing_note=f"Assigned to {selected_agent.name} (Active workload: {selected_agent.current_active_tickets}/{selected_agent.max_capacity}).",
            )

        # 4. Fallback if team/agents are unavailable
        return RoutingResult(
            assigned_agent_id=None,
            routed_team=target_team,
            is_after_hours=False,
            status="QUEUED_UNAVAILABLE",
            routing_note=f"All specialists for {target_team} are currently unavailable or at capacity. Queued for first available agent.",
        )
