"""Import public repositories of a GitHub user as sources/entries.

Facts that code can read exactly (URL, created/pushed dates, languages, dependency files) come from the
API; the language model is only used to read the README text (description, impact).
"""
from __future__ import annotations

import base64
import time
from dataclasses import dataclass, field

import httpx

from .. import errors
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
    url = f"{settings.github_api}{path}"
    try:
        r = client.get(url, params=params, headers=_headers(), timeout=30)
    except httpx.HTTPError as e:
        err = errors.from_network("github", url, e)
        raise err from e
    if r.status_code == 404:
        return None
    if r.status_code in (403, 429) and (r.headers.get("x-ratelimit-remaining") == "0" or r.status_code == 429):
        reset = int(r.headers.get("x-ratelimit-reset", "0") or 0)
        wait = max(1, reset - int(time.time())) if reset else None
        raise errors.AppError(
            "GitHub API rate limit reached", code="github_rate_limited", status=429, source="github", retry_after=wait,
            hint=("Without a token GitHub allows 60 requests per hour, and each repository costs about 5. "
                  "Add GITHUB_TOKEN to .env to raise the limit to 5,000 per hour, or import fewer repositories."))
    if r.status_code == 401:
        raise errors.AppError("GitHub rejected the token", code="github_auth_failed", status=502, source="github",
                              hint="GITHUB_TOKEN in .env is invalid or expired. Create a new fine-grained token.")
    if r.status_code >= 400:
        raise errors.AppError(f"GitHub returned HTTP {r.status_code}", code="github_error", status=502,
                              source="github", hint="Try again later.", details={"body": r.text[:200]})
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
        repos = _get(c, f"/users/{username}/repos", per_page=100, sort="pushed")
        if repos is None:
            raise errors.NotFound(f"GitHub user '{username}' does not exist", code="github_user_not_found",
                                  source="github", hint="Check the spelling of the username.")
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
