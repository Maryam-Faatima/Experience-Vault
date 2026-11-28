"""Typed tool registry and planner agent (Fig. 3 and Table VIII of the proposal).

The model picks a tool and arguments; code checks the tool exists, validates its permission level and
executes it. Tools with risk 'high' can never run from the planner: they create an approval request instead.
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Callable

from ..db import audit
from ..llm import get_router
from ..schemas import ToolPlan
from ..vault import service
from . import readme


@dataclass
class Tool:
    name: str
    risk: str  # low | high
    doc: str
    fn: Callable


def _read_readme(ctx, owner: str, repo: str | None = None):
    from . import github
    text, _ = github.get_file(owner, repo or owner, "README.md", ctx.get("token"))
    return {"chars": len(text), "has_section": readme.START in text}


def _search_vault(ctx, query: str, k: int = 5):
    from ..tailor.retrieval import retrieve
    entries = service.list_entries(ctx["db"], ctx["user_id"], "confirmed")
    top = retrieve(query, entries)[:k]
    return [{"entry_id": i, "score": round(s, 4)} for i, s in top]


def _propose_diff(ctx, owner: str, repo: str | None = None):
    entries = service.list_entries(ctx["db"], ctx["user_id"], "confirmed")
    req = readme.propose_readme_diff(ctx["db"], ctx["user_id"], owner, entries, ctx.get("current_readme"),
                                     ctx.get("token"), repo=repo)
    return {"approval_request_id": req.id, "status": req.status}


def _push(ctx, request_id: int):
    return readme.push_readme(ctx["db"], ctx["user_id"], request_id, ctx.get("token"))


REGISTRY: dict[str, Tool] = {t.name: t for t in [
    Tool("read_readme", "low", "args {owner, repo?}: read a README (repo defaults to the profile repo owner/owner)", _read_readme),
    Tool("search_vault", "low", "args {query,k}: hybrid search over confirmed vault entries", _search_vault),
    Tool("propose_readme_diff", "low", "args {owner, repo?}: build a README diff from the vault and request approval", _propose_diff),
    Tool("push_readme", "high", "args {request_id}: push an APPROVED diff to GitHub", _push),
]}

PLANNER_SYSTEM = (
    "You are a planner for a profile-sync assistant. Pick exactly ONE tool for the user's request. Tools:\n"
    + "\n".join(f"- {t.name} ({t.risk} risk): {t.doc}" for t in REGISTRY.values())
    + '\nNever claim a change was made. Return JSON: {"tool":"","args":{},"reason":""}.'
)


def run_tool(ctx: dict, name: str, args: dict, via_planner: bool = True) -> dict:
    t = REGISTRY.get(name)
    if t is None:
        return {"ok": False, "error": f"unknown tool {name}"}
    if t.risk == "high" and via_planner:
        # the planner may not execute high-risk tools; the user approves in the UI, which calls push directly
        audit(ctx["db"], ctx["user_id"], "agent", "blocked_high_risk_tool", tool=name)
        ctx["db"].commit()
        return {"ok": False, "error": "high-risk tool requires explicit user approval", "needs_approval": True}
    try:
        res = t.fn(ctx, **args)
    except TypeError as e:
        return {"ok": False, "error": f"bad arguments: {e}"}
    audit(ctx["db"], ctx["user_id"], "agent" if via_planner else "user", "tool_called", tool=name)
    ctx["db"].commit()
    return {"ok": True, "result": res}


def plan_and_run(ctx: dict, request: str) -> dict:
    plan = get_router().complete_json("planner", PLANNER_SYSTEM, f"USER REQUEST: {request}", ToolPlan)
    out = run_tool(ctx, plan.tool, plan.args, via_planner=True)
    return {"plan": plan.model_dump(), **out}
