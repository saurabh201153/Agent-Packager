"""A tiny example agent, packaged as an Agent Bundle.

The packager does not run this code; it captures it (and the manifest, prompts,
tools, and pinned deps) into an immutable, content-addressed artifact that an
agent runtime executes. The shape mirrors a typical ``ctx``-based entrypoint.
"""

from __future__ import annotations


def research_agent(ctx, query: str) -> str:
    plan = ctx.step("plan", _make_plan, query)
    sources = ctx.step("search", _search, plan)
    notes = ctx.llm("read", f"extract findings from {sources}")
    return ctx.step("finalize", _finalize, notes)


def _make_plan(query: str) -> list[str]:
    return [f"investigate: {query}", "gather sources", "synthesize"]


def _search(plan: list[str]) -> list[str]:
    return [f"source for: {step}" for step in plan]


def _finalize(notes: str) -> str:
    return f"summary: {notes}"
