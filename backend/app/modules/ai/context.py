"""AI context builder (plan §4.20; prompt/context assembly).

Builds the *business context* fed to the model as SEO-friendly data, never as
instructions (plan §4.20, PR-04): business profile + active goals projection.
Every insertion is token-budgeted so a citizen's config cannot blow the window;
abstractions do not include secrets, raw HTML, or uncontrolled external content
(PR-02/PR-04, MCP Sec §19). This module is synchronous SQL reads only — no
policy, no limits, no provider I/O (those live in runtime/limits/usage).
"""

from __future__ import annotations

import json
from dataclasses import dataclass, field
from datetime import date, datetime
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models.business import BusinessProfile
from app.models.goal import Goal

DEFAULT_BUDGET_TOKENS = 1_600
DEFAULT_GOALS_LIMIT = 5
DEFAULT_GOAL_SECTION_MAX_TOKENS = 800
# Bounded knowledge (RAG) section (Phase 6 §15).
DEFAULT_KNOWLEDGE_SECTION_MAX_TOKENS = 1_200
DEFAULT_KNOWLEDGE_K = 5

_CONTEXT_KEYS = (
    "business_name",
    "industry",
    "description",
    "website",
    "timezone",
    "usp",
    "target_audience",
    "products_services",
    "brand_voice",
    "marketing_goals",
    "competitors",
    "contact_info",
)


@dataclass
class GoalProjection:
    """Compact, tenant-scoped projection of an active goal."""

    id: int
    title: str
    objective_type: str
    priority: str
    status: str
    deadline: str | None
    target_value: str | None
    current_value: str | None
    unit: str | None

    def as_tokens_estimate(self) -> int:
        """Rough token estimate for budgeting (conservative ~4 chars/token)."""
        return max(16, len(self.to_line()) // 4)

    def to_line(self) -> str:
        fields = [
            f"id={self.id}",
            f"type={self.objective_type}",
            f"priority={self.priority}",
            f"status={self.status}",
        ]
        if self.deadline:
            fields.append(f"deadline={self.deadline}")
        if self.target_value is not None:
            fields.append(f"target={self.target_value}{self.unit or ''}")
        if self.current_value is not None:
            fields.append(f"current={self.current_value}{self.unit or ''}")
        return " ".join([self.title, "|", *fields])


@dataclass
class BusinessContext:
    """Projected business profile + live goals used by the prompt assembler."""

    business_name: str | None = None
    industry: str | None = None
    description: str | None = None
    website: str | None = None
    timezone: str | None = None
    usp: str | None = None
    target_audience: str | None = None
    products_services: str | None = None
    brand_voice: str | None = None
    marketing_goals: str | None = None
    competitors: str | None = None
    goals: list[GoalProjection] = None  # type: ignore[assignment]
    has_profile: bool = False
    has_goals: bool = False
    # Bounded, tenant-scoped knowledge section (Phase 6 §15) — rendered as
    # DATA only, one string per retrieved chunk (highest score first).
    knowledge: list[str] = field(default_factory=list)
    has_knowledge: bool = False

    def __post_init__(self) -> None:
        if self.goals is None:
            self.goals = []

    @property
    def token_estimate(self) -> int:
        return (
            sum(projection.as_tokens_estimate() for projection in self.goals)
            + sum(len(line) // 4 for line in self.knowledge)
            + sum(
                len(getattr(self, key) or "") // 4
                for key in _CONTEXT_KEYS
                if isinstance(getattr(self, key, None), str)
            )
        )

    def to_prompt_section(self, *, max_tokens: int = DEFAULT_BUDGET_TOKENS) -> str:
        """Render the context section, truncating longest fields under budget.

        Deterministic: fields are dropped from the end when the budget is
        exceeded, so the same org always composes the same context.
        """
        lines: list[str] = []
        for key in _CONTEXT_KEYS:
            value = getattr(self, key, None)
            if isinstance(value, str) and value:
                lines.append(f"{key}: {value}")

        if self.goals:
            goals_line = "\n".join(p.to_line() for p in self.goals)
            lines.append(f"active_goals:\n{goals_line}")

        if self.has_knowledge and self.knowledge:
            knowledge_line = "\n".join(self.knowledge)
            lines.append(f"business_knowledge:\n{knowledge_line}")

        # Token budget enforcement: drop trailing lines while over budget.
        used = sum(len(line) // 4 for line in lines)
        while lines and used > max_tokens:
            removed = lines.pop()
            used -= len(removed) // 4
        return "\n".join(lines)


class ContextBuilder:
    """Builds the tenant context for an AI operation synchronously."""

    def __init__(
        self,
        db: Session,
        *,
        goals_limit: int = DEFAULT_GOALS_LIMIT,
        goal_section_max_tokens: int = DEFAULT_GOAL_SECTION_MAX_TOKENS,
        knowledge_enabled: bool = True,
        knowledge_section_max_tokens: int = DEFAULT_KNOWLEDGE_SECTION_MAX_TOKENS,
        knowledge_k: int = DEFAULT_KNOWLEDGE_K,
    ) -> None:
        self._db = db
        self._goals_limit = goals_limit
        self._goal_section_max_tokens = goal_section_max_tokens
        self._knowledge_enabled = knowledge_enabled
        self._knowledge_section_max_tokens = knowledge_section_max_tokens
        self._knowledge_k = knowledge_k

    @staticmethod
    def _safe_string(value: Any, *, max_chars: int = 2_000) -> str | None:
        """Project a DB value into a plain string or None."""
        if value is None:
            return None
        if isinstance(value, bool):
            return str(value).lower()
        text = str(value).strip()
        return text[:max_chars] if text else None

    @staticmethod
    def _json_summary(value: Any, *, max_chars: int = 1_200) -> str | None:
        """Render JSONB dict/list as a compact single-line summary (no internals)."""
        if value is None:
            return None
        if isinstance(value, str):
            value = {"raw": value}
        try:
            text = json.dumps(value, ensure_ascii=True, separators=(",", ":"), default=str)
        except (TypeError, ValueError):
            return None
        return text[:max_chars] if text else None

    @staticmethod
    def _fmt_ts(value: datetime | None) -> str | None:
        if value is None:
            return None
        if isinstance(value, date) and not isinstance(value, datetime):
            return value.isoformat()
        return value.isoformat()

    @staticmethod
    def _fmt_num(value: Any) -> str | None:
        if value is None:
            return None
        return str(value)

    def build_goals(
        self, *, organization_id: int, employee_id: int | None = None
    ) -> list[GoalProjection]:
        """Project live goals (optionally employee-bound) for the prompt.

        Only tenant-scoped, currently-live goals are surfaced (plan §4.20);
        internal/draft/deleted state is excluded from model context.
        """
        where = [
            Goal.organization_id == organization_id,
            Goal.status.notin_(("DRAFT", "CANCELLED")),
        ]
        if employee_id is not None:
            # Org-level goals (employee NULL) plus this employee's own goals.
            where.append((Goal.employee_id == employee_id) | (Goal.employee_id.is_(None)))
        stmt = (
            select(Goal)
            .where(*where)
            .order_by(Goal.priority.asc(), Goal.deadline.asc().nulls_last(), Goal.id.asc())
            .limit(self._goals_limit)
        )
        rows = self._db.scalars(stmt).all()
        projections: list[GoalProjection] = []
        for goal in rows:
            projections.append(
                GoalProjection(
                    id=goal.id,
                    title=self._safe_string(goal.title) or "untitled",
                    objective_type=goal.objective_type,
                    priority=goal.priority,
                    status=goal.status,
                    deadline=self._fmt_ts(goal.deadline),
                    target_value=self._fmt_num(goal.target_value),
                    current_value=self._fmt_num(goal.current_value),
                    unit=self._safe_string(goal.unit, max_chars=40),
                )
            )
            if len(projections) >= self._goals_limit:
                break
        return projections

    def build_knowledge(
        self,
        *,
        retrieved: Any,
    ) -> BusinessContext:
        """Render a bounded `business_knowledge:` DATA section from retrieved chunks.

        Never a source of instructions (SEC-08 / PR-04): chunk text is emitted
        verbatim under a labeled key, each with a `[n] · source · title/heading`
        citation pointer. Highest-scoring chunks are kept first; the section is
        truncated from the END (lowest score) to the configured budget.
        """
        context = BusinessContext()
        if not self._knowledge_enabled:
            return context
        chunks = list(getattr(retrieved, "retrieved", None) or [])[: self._knowledge_k]
        if not chunks:
            return context
        lines: list[str] = []
        for index, chunk in enumerate(chunks, start=1):
            parts = []
            if getattr(chunk, "source_name", None):
                parts.append(str(chunk.source_name))
            if getattr(chunk, "heading", None):
                parts.append(str(chunk.heading))
            elif getattr(chunk, "document_title", None):
                parts.append(str(chunk.document_title))
            body = str(getattr(chunk, "content", "")).strip()
            if not body:
                continue
            citation = " · ".join(parts)
            line = f"[{index}]{(' · ' + citation) if citation else ''} {body}"
            lines.append(line)
            if len(lines) >= self._knowledge_k:
                break
        used = sum(len(line) // 4 for line in lines)
        while lines and used > self._knowledge_section_max_tokens:
            removed = lines.pop()
            used -= len(removed) // 4
        context.knowledge = lines
        context.has_knowledge = bool(lines)
        return context

    def build(
        self, *, organization_id: int, employee_id: int | None = None
    ) -> BusinessContext:
        """Build the full tenant context (profile + live goals + knowledge)."""
        profile = self._db.scalars(
            select(BusinessProfile).where(
                BusinessProfile.organization_id == organization_id
            )
        ).one_or_none()

        context = BusinessContext()
        if profile is not None:
            context = BusinessContext(
                business_name=self._safe_string(profile.business_name),
                industry=self._safe_string(profile.industry),
                description=self._safe_string(profile.description, max_chars=1_200),
                website=self._safe_string(profile.website, max_chars=500),
                timezone=self._safe_string(profile.timezone, max_chars=40),
                usp=self._safe_string(profile.usp, max_chars=800),
                target_audience=self._json_summary(profile.target_audience),
                products_services=self._json_summary(profile.products_services, max_chars=800),
                brand_voice=self._json_summary(profile.brand_voice, max_chars=600),
                marketing_goals=self._json_summary(profile.marketing_goals),
                competitors=self._json_summary(profile.competitors, max_chars=700),
                has_profile=True,
            )

        goals = self.build_goals(organization_id=organization_id, employee_id=employee_id)
        context.goals = goals
        context.has_goals = bool(goals)
        return context


__all__ = ["BusinessContext", "ContextBuilder", "GoalProjection"]
