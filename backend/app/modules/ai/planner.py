"""Planner agent (Phase 5 §1, §6 — the first AI Employee Engine sub-engine).

The planner turns a business goal into a validated, bounded structured plan
(`StructuredPlan`) that the Task Engine can persist into `plans.plan_json` and
the Plan approval gate can materialize. It is the ONLY planner-surface in the AI
module: prompt construction + structured parse live here; the task engine never
talks to a provider directly — it always goes through `AIEmployeeRuntime`, so
every planner call is employee-gated, policy-checked, limits-preflighted, and
always metered into `usage_records` exactly like an `ai.generate` call (§5 gate
1).

Hard rules enforced here (SEC-07, D-READ-ONLY-GEN):
- The GOAL content is data placed in the user (turn) layer — never in the
  system layer — so a hostile goal body cannot override model instructions.
- Output is structured JSON validated by `StructuredPlan` Pydantic bounds
  (action_type allowlist, task/step/input caps — D-PH5-DEPTH). A malformed or
  overreaching plan is a generation FAILURE; it is never persisted and never
  auto-executes (§5 gate 2, §11 prompt-injection row).
"""

from __future__ import annotations

import json
from dataclasses import dataclass
from typing import Any

from sqlalchemy.orm import Session

from app.models.constants import MAX_DEPENDS_ON, MAX_STEPS_PER_TASK, MAX_TASKS_PER_PLAN
from app.modules.ai import errors
from app.modules.ai.runtime import AIEmployeeRuntime
from app.modules.tasks.schemas import StructuredPlan

_PLAN_SPEC = (
    "Return a single JSON object (no prose, no code fences) that implements "
    "this goal as an ordered plan. Schema:\n"
    '{\n'
    '  "title": "<plan title, <=255 chars>",\n'
    '  "summary": "<short plan summary, <=4000 chars>",\n'
    '  "tasks": [\n'
    '    {\n'
    '      "position": 1,\n'
    '      "title": "<=255 chars",\n'
    '      "description": "<=2000 chars",\n'
    '      "task_type": "GENERATION" | "ACTION",\n'
    '      "priority": "LOW" | "MEDIUM" | "HIGH" | "URGENT",\n'
    '      "depends_on": [<earlier task positions, optional>],\n'
    '      "steps": [\n'
    '        {\n'
    '          "position": 1,\n'
    '          "action_type": "ai_generate" | "controlled_action",\n'
    '          "input": { "instruction": "<=8000 chars, <=20 fields" }\n'
    '        }\n'
    "      ]\n"
    "    }\n"
    "  ]\n"
    "}\n"
    f"Rules:\n"
    f"- 1 to {MAX_TASKS_PER_PLAN} tasks; each task 1 to {MAX_STEPS_PER_TASK} steps;\n"
    f"  depends_on references only EARLIER positions in the same plan and at\n"
    f"  most {MAX_DEPENDS_ON} entries.\n"
    "- No external execution exists yet: 'controlled_action' steps describe an\n"
    "  ACTION to defer to a future phase (always approval-gated, never executed\n"
    "  now); 'ai_generate' steps are read-only generation/analysis.\n"
    "- Only the JSON object above; nothing else."
)


@dataclass
class PlannerResult:
    """Outcome of one planner generation call."""

    structured: StructuredPlan
    text: str


def build_planner_request(goal_text: str, *, max_chars: int = 4_000) -> str:
    """Compose the user (turn) layer: goal data + the structured-output spec.

    `goal_text` is uncontrolled external content and is wrapped as DATA below
    the spec, never concatenated into system instructions (PR-04).
    """
    bounded = (goal_text or "").strip()[:max_chars] or "(no goal detail provided)"
    return (
        "Produce a task plan for the following goal.\n\n"
        f"[Goal]\n{bounded}\n\n"
        "[Output spec]\n" + _PLAN_SPEC
    )


def parse_structured_plan(text: str) -> StructuredPlan:
    """Parse a model response into a validated `StructuredPlan`.

    Raises `AIPlannerError` on anything that is not a conforming plan so the
    caller can store a generation error (code + message) on the DRAFT shell
    without ever persisting partial/overreaching output.
    """
    raw = (text or "").strip()
    start, end = raw.find("{"), raw.rfind("}")
    if start < 0 or end <= start:
        raise errors.AIPlannerError(
            "Planner output was not a JSON object", code="PLAN_PARSE_INVALID_JSON"
        )
    try:
        data = json.loads(raw[start : end + 1])
    except (TypeError, ValueError) as exc:
        raise errors.AIPlannerError(
            "Planner output contained malformed JSON", code="PLAN_PARSE_INVALID_JSON"
        ) from exc
    if not isinstance(data, dict):
        raise errors.AIPlannerError(
            "Planner output was not an object", code="PLAN_PARSE_INVALID_JSON"
        )
    try:
        return StructuredPlan.model_validate(data)
    except Exception as exc:  # noqa: BLE001 - pydantic ValidationError
        raise errors.AIPlannerError(
            "Planner output failed backend validation (bounded/shape)",
            code="PLAN_PARSE_VALIDATION",
        ) from exc


def goal_to_text(goal: Any) -> str:
    """Project a `Goal` row into a compact data summary for the planner."""
    milestones = goal.milestones
    lines = [
        f"Title: {goal.title}",
        f"Objective type: {goal.objective_type}",
        f"Status: {goal.status}",
        f"Priority: {goal.priority}",
    ]
    if goal.description:
        lines.append(f"Description: {(goal.description or '')[:2_000]}")
    if goal.target_value is not None:
        lines.append(f"Target: {goal.target_value} {goal.unit or ''}")
    if goal.current_value is not None:
        lines.append(f"Current: {goal.current_value} {goal.unit or ''}")
    if goal.deadline is not None:
        lines.append(f"Deadline: {goal.deadline.isoformat()}")
    if isinstance(milestones, dict):
        text = json.dumps(milestones, ensure_ascii=True, default=str)[:800]
        lines.append(f"Milestones: {text}")
    return "\n".join(lines)


class PlannerAgent:
    """The reusable planner: goal data -> validated structured plan."""

    def __init__(
        self,
        db: Session,
        *,
        runtime: AIEmployeeRuntime | None = None,
    ) -> None:
        self._db = db
        self._runtime = runtime

    def _runtime_for(self) -> AIEmployeeRuntime:
        if self._runtime is not None:
            return self._runtime
        # Application default: build the runtime over the existing db session.
        from app.modules.ai.factory import build_gateway

        return AIEmployeeRuntime(self._db, gateway=build_gateway())

    def generate(
        self,
        *,
        organization_id: int,
        employee_id: int,
        goal: Any,
        user_id: int | None = None,
    ) -> PlannerResult:
        """Run planner generation for one goal through the AI runtime.

        The runtime enforces the employee ACTIVE gate, effective config, context
        assembly, policy, and the atomic limits/budget preflight; the planner
        only supplies the user request (goal data + output spec). Returns the
        validated structure OR raises a typed AIPlannerError / AIError.
        """
        request = build_planner_request(goal_to_text(goal))
        result = self._runtime_for().generate(
            organization_id=organization_id,
            employee_id=employee_id,
            user_request=request,
            user_id=user_id,
        )
        return PlannerResult(text=result.text, structured=parse_structured_plan(result.text))


__all__ = [
    "PlannerAgent",
    "PlannerResult",
    "build_planner_request",
    "goal_to_text",
    "parse_structured_plan",
]
