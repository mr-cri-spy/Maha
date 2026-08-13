"""Effective policy computation (plan §4.11-4.14, AGENT-07; review decision 3).

Computes the *effective* policy for an AI employee from its registry rows
(skills / tools / permissions). Phase 4 posture (review decision 3):

- An ACTIVE employee may perform ordinary READ-ONLY AI generation without
  requiring any tool: ACTIVE + valid config + within budget + valid context +
  policy allows generation = generation is permitted.
- HIGH/CRITICAL tool policies remain DENIED (tool execution does not exist in
  Phase 4; side-effecting execution is a later phase).
- The policy is ADVICE ONLY for capabilities: none of this grants external
  execution authority. The MODEL → CONTEXT → POLICY → APPROVAL → EXECUTION
  invariant is enforced by the runtime, which in Phase 4 never reaches
  execution (plan §3).

When Phase 5 introduces execution capabilities, policy semantics for actions
with side effects must be revisited.
"""

from __future__ import annotations

from dataclasses import dataclass, field

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models.employee import EmployeePermission, EmployeeSkill, EmployeeTool

DENY_REASONS = {
    "risk": "The requested capability is gated behind required approval.",
    "missing": "The employee has no permission for the requested capability.",
}


@dataclass
class StepPolicyDecision:
    """How a task step is gated by backend policy (§6, Phase 5).

    `gate` is one of EXECUTION_GATES:
      - AUTO     — the worker may execute it (ai_generate for an ACTIVE employee).
      - APPROVAL — a human decision is required at the gate (controlled_action
                   in Phase 5 is ALWAYS approval-gated and NEVER executed).
      - DENIED   — the step is not permitted.
    """

    gate: str
    reason: str | None = None
    policy: EffectivePolicy | None = None


@dataclass
class EffectivePolicy:
    """Snapshot of an employee's backend-owned policy registries."""

    organization_id: int
    employee_id: int
    skills: list[str] = field(default_factory=list)
    tools: list[str] = field(default_factory=list)
    permissions: list[str] = field(default_factory=list)
    high_risk_tools: list[str] = field(default_factory=list)
    # Capability grants resolved to their canonical keys (deduped).
    capabilities: list[str] = field(default_factory=list)

    def as_dict(self) -> dict:
        return {
            "organization_id": self.organization_id,
            "employee_id": self.employee_id,
            "skills": self.skills,
            "tools": self.tools,
            "permissions": self.permissions,
            "high_risk_tools": self.high_risk_tools,
            "capabilities": self.capabilities,
        }


@dataclass
class PolicyDecision:
    """Result of evaluating the effective policy for an operation."""

    allowed: bool
    reason: str | None = None
    policy: EffectivePolicy | None = None


class PolicyComputer:
    """Reads the employee's policy registries and evaluates operations."""

    def __init__(self, db: Session) -> None:
        self._db = db

    def effective(self, *, organization_id: int, employee_id: int) -> EffectivePolicy:
        """Snapshot the effective policy (read-only insight).
        """
        skills = self._db.scalars(
            select(EmployeeSkill).where(
                EmployeeSkill.organization_id == organization_id,
                EmployeeSkill.employee_id == employee_id,
            )
        ).all()
        tools = self._db.scalars(
            select(EmployeeTool).where(
                EmployeeTool.organization_id == organization_id,
                EmployeeTool.employee_id == employee_id,
            )
        ).all()
        permissions = self._db.scalars(
            select(EmployeePermission).where(
                EmployeePermission.organization_id == organization_id,
                EmployeePermission.employee_id == employee_id,
            )
        ).all()

        capabilities: list[str] = []
        for skill in skills:
            if skill.enabled:
                capabilities.append(skill.skill_key)
        for tool in tools:
            if tool.enabled:
                capabilities.append(tool.tool_key)
        for permission in permissions:
            if permission.enabled:
                capabilities.append(permission.permission_key)

        high_risk = [
            t.tool_key for t in tools if t.enabled and t.risk_level in ("HIGH", "CRITICAL")
        ]
        return EffectivePolicy(
            organization_id=organization_id,
            employee_id=employee_id,
            skills=[s.skill_key for s in skills],
            tools=[t.tool_key for t in tools],
            permissions=[p.permission_key for p in permissions],
            high_risk_tools=high_risk,
            capabilities=list(dict.fromkeys(capabilities)),
        )

    def decide(self, *, organization_id: int, employee_id: int) -> PolicyDecision:
        """Evaluate whether read-only generation is currently permitted.

        Review decision 3: an ACTIVE employee may perform ordinary read-only AI
        generation WITHOUT requiring a tool. `allowed` reflects that posture:
        the only DENIED case is a HIGH/CRITICAL tool policy (tool execution does
        not exist yet, so a side-effecting tool can never be invoked). LOW /
        MEDIUM tools, skills, and permissions are advisory only — they neither
        grant nor block read-only generation.
        """
        policy = self.effective(organization_id=organization_id, employee_id=employee_id)

        if policy.high_risk_tools:
            return PolicyDecision(
                allowed=False,
                reason=DENY_REASONS["risk"],
                policy=policy,
            )
        # Read-only generation is permitted by default for an ACTIVE employee.
        return PolicyDecision(
            allowed=True,
            reason=(
                "Read-only AI generation is permitted for this ACTIVE employee."
                " No external execution capability exists in Phase 4;"
                " HIGH/CRITICAL tool execution remains denied."
            ),
            policy=policy,
        )

    def decide_step(
        self,
        *,
        organization_id: int,
        employee_id: int,
        action_type: str,
        tool_key: str | None = None,
    ) -> StepPolicyDecision:
        """Decide how a task step is gated (Phase 5, §6).

        `ai_generate`: AUTO for an ACTIVE employee without a HIGH/CRITICAL tool
        policy (extends D-READ-ONLY-GEN from generation to generation-shaped
        tasks); DENIED if a HIGH/CRITICAL tool is material to the step.
        `controlled_action`: ALWAYS approval-gated in Phase 5 — it is a
        placeholder that never executes (the Phase 9 Execution Engine owns the
        action). Unknown action types are DENIED.
        """
        policy = self.effective(organization_id=organization_id, employee_id=employee_id)

        if action_type == "ai_generate":
            if policy.high_risk_tools:
                return StepPolicyDecision(
                    gate="DENIED",
                    reason=DENY_REASONS["risk"],
                    policy=policy,
                )
            return StepPolicyDecision(
                gate="AUTO",
                reason="Read-only generation step is AUTO for this ACTIVE employee.",
                policy=policy,
            )

        if action_type == "controlled_action":
            return StepPolicyDecision(
                gate="APPROVAL",
                reason="Side-effecting actions are approval-gated and deferred to Phase 9.",
                policy=policy,
            )

        return StepPolicyDecision(
            gate="DENIED",
            reason=f"Unknown action type: {action_type}",
            policy=policy,
        )


__all__ = [
    "DENY_REASONS",
    "EffectivePolicy",
    "PolicyComputer",
    "PolicyDecision",
    "StepPolicyDecision",
]
