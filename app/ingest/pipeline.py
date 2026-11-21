"""End-to-end import paths used by the API and the evaluation scripts."""
from __future__ import annotations

from ..llm.router import LLMError
from ..schemas import ExtractedEntry
from ..vault import service
from .extract import extract_entries, postprocess, regex_extract
from .github_import import RepoInfo, fetch_repos
from .parse import parse_bytes


def import_text(db, user_id: str, name: str, text: str, kind: str = "cv", raw: bytes | None = None,
                extractor: str = "llm", dedup_mode: str = "full") -> dict:
    src = service.add_source(db, user_id, kind, name, text, raw)
    try:
        if extractor == "regex":
            extracted = postprocess(regex_extract(text), text)
            method = "regex"
        else:
            extracted, method = extract_entries(text, kind), "llm"
    except LLMError as e:
        db.commit()
        return {"source_id": src.id, "entries": [], "error": f"extraction failed, queued for manual entry: {e}"}
    res = service.stage_import(db, user_id, src, extracted, method=method, dedup_mode=dedup_mode)
    return {"source_id": src.id, "entries": res}


def import_file(db, user_id: str, name: str, data: bytes, kind: str = "cv", **kw) -> dict:
    return import_text(db, user_id, name, parse_bytes(name, data), kind, raw=data, **kw)


def _apply_repo_facts(e: ExtractedEntry, r: RepoInfo) -> ExtractedEntry:
    """Facts the GitHub API states exactly override whatever the model wrote."""
    e.url = r.url
    e.kind = "project"
    e.start = r.created or e.start
    e.end = r.pushed or e.end
    if e.start and e.end and e.end < e.start:
        e.end = e.start
    e.tech_stack = sorted(set(e.tech_stack) | set(r.languages) | set(r.dep_skills))
    return e


def import_github(db, user_id: str, username: str, limit: int = 12) -> dict:
    repos = fetch_repos(username, limit)
    all_res, errors = [], []
    for r in repos:
        text = r.as_text()
        src = service.add_source(db, user_id, "repo", r.url, text)
        try:
            ex = extract_entries(text, "repo")
        except LLMError as e:
            errors.append(f"{r.name}: {e}")
            continue
        ex = ex[:1]  # one repository = one project entry
        items = [(_apply_repo_facts(e, r), miss, rej) for e, miss, rej in ex]
        all_res += service.stage_import(db, user_id, src, items)
    return {"entries": all_res, "errors": errors, "repos": len(repos)}
