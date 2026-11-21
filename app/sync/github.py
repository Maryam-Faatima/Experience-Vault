"""GitHub REST client for the user's profile repository (owner/owner, README.md).

Intended credential: a GitHub App installation or fine-grained token limited to that one repository with
`contents: write`. The token is passed in per call so it can come from the encrypted token store.
"""
from __future__ import annotations

import base64
from typing import Optional

import httpx

from ..config import settings


class GitHubError(RuntimeError):
    pass


def _h(token: Optional[str]) -> dict:
    h = {"Accept": "application/vnd.github+json", "X-GitHub-Api-Version": "2022-11-28"}
    tok = token or settings.github_token
    if tok:
        h["Authorization"] = f"Bearer {tok}"
    return h


def get_file(owner: str, repo: str, path: str = "README.md", token: Optional[str] = None) -> tuple[str, Optional[str]]:
    """Returns (content, sha). Missing file -> ("", None)."""
    r = httpx.get(f"{settings.github_api}/repos/{owner}/{repo}/contents/{path}", headers=_h(token), timeout=30)
    if r.status_code == 404:
        return "", None
    if r.status_code != 200:
        raise GitHubError(f"GET contents {r.status_code}: {r.text[:200]}")
    j = r.json()
    return base64.b64decode(j["content"]).decode("utf-8", "replace"), j["sha"]


def put_file(owner: str, repo: str, content: str, sha: Optional[str], message: str, path: str = "README.md",
             token: Optional[str] = None) -> dict:
    body = {"message": message, "content": base64.b64encode(content.encode()).decode()}
    if sha:
        body["sha"] = sha
    r = httpx.put(f"{settings.github_api}/repos/{owner}/{repo}/contents/{path}", headers=_h(token), json=body, timeout=30)
    if r.status_code not in (200, 201):
        raise GitHubError(f"PUT contents {r.status_code}: {r.text[:200]}")
    return r.json()
