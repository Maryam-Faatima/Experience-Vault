"""GitHub REST client for the user's profile repository (owner/owner, README.md).

Intended credential: a GitHub App installation or fine-grained token limited to that one repository with
`contents: write`. The token is passed in per call so it can come from the encrypted token store.
Every failure is raised as an AppError that says what went wrong and how to fix it.
"""
from __future__ import annotations

import base64
from typing import Optional

import httpx

from .. import errors
from ..config import settings


class GitHubError(errors.AppError):
    status = 502
    code = "github_error"


def _h(token: Optional[str]) -> dict:
    h = {"Accept": "application/vnd.github+json", "X-GitHub-Api-Version": "2022-11-28"}
    tok = token or settings.github_token
    if tok:
        h["Authorization"] = f"Bearer {tok}"
    return h


def explain(r: httpx.Response, action: str, owner: str, repo: str, has_token: bool) -> GitHubError:
    """Turn a GitHub error response into a precise, fixable message."""
    target = f"{owner}/{repo}"
    body = r.text[:300]
    if r.status_code == 401:
        if not has_token:
            return GitHubError(f"GitHub needs a token to {action}", code="github_token_missing", status=400,
                               source="github", hint="Save a fine-grained token on the GitHub profile page "
                               "(or set GITHUB_TOKEN in .env), then try again.")
        return GitHubError("GitHub rejected the saved token", code="github_auth_failed", source="github",
                           hint="The token is wrong, expired or revoked. Create a new fine-grained token and save it again.")
    if r.status_code == 403:
        if r.headers.get("x-ratelimit-remaining") == "0":
            return GitHubError("GitHub API rate limit reached", code="github_rate_limited", status=429, source="github",
                               hint="Wait for the limit to reset, or use a token to raise the limit.")
        return GitHubError(f"The token is not allowed to {action} on {target}", code="github_forbidden", source="github",
                           hint=f"Edit the fine-grained token: give it access to the repository {target} and set "
                                "Repository permissions > Contents to Read and write.")
    if r.status_code == 404:
        return GitHubError(f"Repository {target} was not found, or the token cannot see it", code="github_repo_not_found",
                           status=404, source="github",
                           hint=(f"{target} is GitHub's special profile repository (named exactly like the username). "
                                 "Either create it on GitHub, or type an existing repository in the Repository field. "
                                 if owner == repo else
                                 f"Check the spelling of {target}. ")
                                + "If it exists, add it to the token's repository access.")
    if r.status_code in (409, 422):
        return GitHubError("GitHub refused the update because the README changed or the request was invalid",
                           code="github_conflict", status=409, source="github",
                           hint="Draft a new README change and approve it again.", details={"body": body})
    return GitHubError(f"GitHub returned HTTP {r.status_code} while trying to {action}", source="github",
                       hint="Try again later.", details={"body": body})


def _send(method: str, url: str, token: Optional[str], **kw) -> httpx.Response:
    try:
        return httpx.request(method, url, headers=_h(token), timeout=30, **kw)
    except httpx.HTTPError as e:
        raise errors.from_network("github", url, e) from e


def get_file(owner: str, repo: str, path: str = "README.md", token: Optional[str] = None) -> tuple[str, Optional[str]]:
    """Returns (content, sha). Missing file -> ("", None)."""
    r = _send("GET", f"{settings.github_api}/repos/{owner}/{repo}/contents/{path}", token)
    if r.status_code == 404:
        return "", None
    if r.status_code != 200:
        raise explain(r, "read the README", owner, repo, bool(token or settings.github_token))
    j = r.json()
    return base64.b64decode(j["content"]).decode("utf-8", "replace"), j["sha"]


def put_file(owner: str, repo: str, content: str, sha: Optional[str], message: str, path: str = "README.md",
             token: Optional[str] = None) -> dict:
    body = {"message": message, "content": base64.b64encode(content.encode()).decode()}
    if sha:
        body["sha"] = sha
    r = _send("PUT", f"{settings.github_api}/repos/{owner}/{repo}/contents/{path}", token, json=body)
    if r.status_code not in (200, 201):
        raise explain(r, "update the README", owner, repo, bool(token or settings.github_token))
    return r.json()
