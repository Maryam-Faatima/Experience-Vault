"""F6: GitHub profile README sync with an explicit approval gate.

Flow: propose (build diff, store ApprovalRequest) -> user approves the exact diff -> push (only if approved,
hash matches and the remote file has not changed) -> audit log. Nothing is written without approval.
"""
from __future__ import annotations

import difflib
import hashlib
from typing import Optional

from sqlalchemy import select

from ..db import ApprovalRequest, Entry, audit
from ..security import get_token
from . import github

START, END = "<!-- experience-vault:start -->", "<!-- experience-vault:end -->"


def build_section(entries: list) -> str:
    """Deterministic profile block from confirmed vault entries only (no model-written facts)."""
    projects = sorted([e for e in entries if e.kind in ("project", "work") and e.status == "confirmed"],
                      key=lambda e: (e.end or "9999", e.start or ""), reverse=True)[:6]
    lines = [START, "### Projects", ""]
    for e in projects:
        name = f"[{e.title}]({e.url})" if e.url else e.title
        tech = f" `{'` `'.join(e.tech_stack[:6])}`" if e.tech_stack else ""
        desc = (e.description or "").strip().split("\n")[0][:140]
        lines.append(f"- **{name}**{tech} {('- ' + desc) if desc else ''}".rstrip())
        for imp in (e.impact or [])[:1]:
            lines.append(f"  - {imp}")
    lines += ["", END]
    return "\n".join(lines)


def merge_section(current: str, section: str) -> str:
    if START in current and END in current:
        a, b = current.index(START), current.index(END) + len(END)
        return current[:a] + section + current[b:]
    sep = "\n\n" if current and not current.endswith("\n\n") else ""
    return current + sep + section + "\n"


def make_diff(old: str, new: str, name: str = "README.md") -> str:
    return "".join(difflib.unified_diff(old.splitlines(True), new.splitlines(True), f"a/{name}", f"b/{name}"))


def _hash(diff: str, new: str) -> str:
    return hashlib.sha256((diff + "\0" + new).encode()).hexdigest()


def split_target(target: str) -> tuple[str, str, str]:
    """'owner/repo:README.md' -> (owner, repo, path)."""
    repo_part, _, path = target.partition(":")
    owner, _, repo = repo_part.partition("/")
    return owner, repo or owner, path or "README.md"


def propose_readme_diff(db, user_id: str, owner: str, entries: list, current: Optional[str] = None,
                        token: Optional[str] = None, repo: Optional[str] = None) -> ApprovalRequest:
    """repo defaults to owner/owner, GitHub's special profile repository whose README shows on the profile page."""
    repo = (repo or owner).strip()
    token = token or get_token(db, user_id, "github")
    if current is None:
        current, _ = github.get_file(owner, repo, "README.md", token)
    new = merge_section(current, build_section(entries))
    diff = make_diff(current, new)
    req = ApprovalRequest(user_id=user_id, action="push_readme", target=f"{owner}/{repo}:README.md", diff=diff,
                          diff_hash=_hash(diff, new), new_content=new, status="pending")
    db.add(req)
    audit(db, user_id, "system", "approval_requested", target=req.target, diff_hash=req.diff_hash)
    db.commit()
    return req


def decide(db, user_id: str, request_id: int, approve: bool) -> ApprovalRequest:
    req = db.get(ApprovalRequest, request_id)
    if not req or req.user_id != user_id:
        raise KeyError(request_id)
    if req.status != "pending":
        raise PermissionError(f"request already {req.status}")
    req.status = "approved" if approve else "rejected"
    audit(db, user_id, "user", "approval_approved" if approve else "approval_rejected", request_id=req.id,
          diff_hash=req.diff_hash)
    db.commit()
    return req


class ApprovalRequired(PermissionError):
    pass


def push_readme(db, user_id: str, request_id: int, token: Optional[str] = None) -> dict:
    req = db.get(ApprovalRequest, request_id)
    if not req or req.user_id != user_id:
        raise KeyError(request_id)
    if req.status != "approved":
        raise ApprovalRequired("this change has not been approved")
    if _hash(req.diff, req.new_content) != req.diff_hash:
        raise ApprovalRequired("approved diff no longer matches the content to push")
    owner, repo, path = split_target(req.target)
    token = token or get_token(db, user_id, "github")
    current, sha = github.get_file(owner, repo, path, token)
    if make_diff(current, req.new_content) != req.diff:
        raise ApprovalRequired("the remote README changed since the diff was approved; propose a new diff")
    out = github.put_file(owner, repo, req.new_content, sha, "Update profile via Experience Vault", path, token)
    req.status = "executed"
    audit(db, user_id, "system", "readme_pushed", target=req.target, diff_hash=req.diff_hash,
          commit=out.get("commit", {}).get("sha"))
    db.commit()
    return out
