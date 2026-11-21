"""Import public repositories of a GitHub user as sources/entries.

Facts that code can read exactly (URL, created/pushed dates, languages, dependency files) come from the
API; the language model is only used to read the README text (description, impact).
"""
from __future__ import annotations

import base64
from dataclasses import dataclass, field

import httpx

from ..config import settings
from ..skills import find_skills, norm_skills


def _headers() -> dict:
    h = {"Accept": "application/vnd.github+json", "X-GitHub-Api-Version": "2022-11-28"}
    if settings.github_token:
        h["Authorization"] = f"Bearer {settings.github_token}"
    return h


@dataclass
class RepoInfo:
    name: str
    url: str
    description: str
    created: str  # YYYY-MM
    pushed: str
    languages: list[str]
    readme: str
    dep_skills: list[str] = field(default_factory=list)
    files: list[str] = field(default_factory=list)

    def as_text(self) -> str:
        return (f"Repository: {self.name}\nURL: {self.url}\nDescription: {self.description}\n"
                f"Languages: {', '.join(self.languages)}\nREADME:\n{self.readme[:6000]}")


def _get(client: httpx.Client, path: str, **params):
    r = client.get(f"{settings.github_api}{path}", params=params, headers=_headers(), timeout=30)
    if r.status_code == 404:
        return None
    r.raise_for_status()
    return r.json()


def dependency_skills(client: httpx.Client, full_name: str, tree: list[str]) -> list[str]:
    """Evidence for skill verification: skills implied by Dockerfile, package.json, requirements.txt."""
    found: list[str] = []
    for path in tree:
        base = path.lower().split("/")[-1]
        if base in ("dockerfile", "docker-compose.yml", "package.json", "requirements.txt", "pyproject.toml"):
            j = _get(client, f"/repos/{full_name}/contents/{path}")
            if j and j.get("content"):
                txt = base64.b64decode(j["content"]).decode("utf-8", "replace")
                found += find_skills(txt)
                if base.startswith("docker"):
                    found.append("Docker")
    return norm_skills(found)


def fetch_repos(username: str, limit: int = 12) -> list[RepoInfo]:
    out: list[RepoInfo] = []
    with httpx.Client() as c:
        repos = _get(c, f"/users/{username}/repos", per_page=100, sort="pushed") or []
        for r in [r for r in repos if not r.get("fork")][:limit]:
            full = r["full_name"]
            langs = list((_get(c, f"/repos/{full}/languages") or {}).keys())
            rd = _get(c, f"/repos/{full}/readme")
            readme = base64.b64decode(rd["content"]).decode("utf-8", "replace") if rd and rd.get("content") else ""
            tree_j = _get(c, f"/repos/{full}/git/trees/{r.get('default_branch', 'main')}", recursive=1) or {}
            tree = [t["path"] for t in tree_j.get("tree", []) if t.get("type") == "blob"][:300]
            out.append(RepoInfo(
                name=r["name"], url=r["html_url"], description=r.get("description") or "",
                created=(r.get("created_at") or "")[:7], pushed=(r.get("pushed_at") or "")[:7],
                languages=norm_skills(langs), readme=readme,
                dep_skills=dependency_skills(c, full, tree), files=tree[:50]))
    return out
