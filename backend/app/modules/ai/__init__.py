"""AI module — AI Gateway, runtime foundation, and configuration surfaces (Phase 4).

The AI module implements the approved Phase 4 scope: provider abstraction,
model registry, the AI Gateway, context/prompt assembly, limit/budget
enforcement, usage metering, and the AI Employee interaction foundation
(the internal runtime later phases call). It deliberately contains NO
execution machinery: no tools, MCP, sub-agents, orchestration, or publishing.
See docs/PHASE_4_AI_EMPLOYEE_PLAN.md §4.35 for the IN/DEFERRED boundary.
"""
