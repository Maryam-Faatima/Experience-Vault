"""End-to-end import paths used by the API and the evaluation scripts.

API-saving rules applied here, before any model is called:
  - a document whose bytes were already imported by this user is not extracted again
  - a repository whose README text is unchanged since the last import is skipped
  - a repository with no README is built from GitHub's own facts (no model call needed)
"""
from __future__ import annotations

from sqlalchemy import select

from ..db import Entry, EvidenceLink, Source
from ..errors import AppError
from ..llm.router import LLMError
from ..schemas import ExtractedEntry
from ..vault import service
from .extract import extract_entries, missing_fields, postprocess, regex_extract
from .github_import import RepoInfo, fetch_repos
from .parse import parse_bytes, sha256


def _already_imported(db, user_id: str, digest: str):
    # Only a source that produced entries counts: a failed extraction (provider down) must not block a retry of the same file.
    produced = select(EvidenceLink.source_id)
    return db.scalar(select(Source).where(Source.user_id == user_id, Source.sha256 == digest, Source.id.in_(produced))
                     .order_by(Source.id))


def _entries_of(db, source_id: int) -> list[dict]:
    # An IN (subquery) instead of JOIN ... DISTINCT: PostgreSQL cannot compare JSON columns, so SELECT DISTINCT on entries fails there.
    linked = select(EvidenceLink.entry_id).where(EvidenceLink.source_id == source_id)
    rows = db.scalars(select(Entry).where(Entry.id.in_(linked)).order_by(Entry.id))
    return [{"entry_id": e.id, "status": "unchanged", "title": e.title, "match_id": None, "conflicts": [],
             "missing": e.missing, "rejected_impact": []} for e in rows]


def _error_payload(e: LLMError) -> dict:
    return e.to_dict()["error"]


def import_text(db, user_id: str, name: str, text: str, kind: str = "cv", raw: bytes | None = None,
                extractor: str = "llm", dedup_mode: str = "full", force: bool = False) -> dict:
    digest = sha256(raw if raw is not None else text.encode())
    prev = None if force else _already_imported(db, user_id, digest)
    if prev is not None:
        return {"source_id": prev.id, "entries": _entries_of(db, prev.id), "skipped": True,
                "note": f"'{name}' was already imported, so it was not sent to the model again."}
    src = service.add_source(db, user_id, kind, name, text, raw)
    try:
        if extractor == "regex":
            extracted = postprocess(regex_extract(text), text)
            method = "regex"
        else:
            extracted, method = extract_entries(text, kind), "llm"
    except LLMError as e:
        db.commit()
        return {"source_id": src.id, "entries": [], "error": f"Extraction failed and was queued for manual entry: {e.message}",
                "error_detail": _error_payload(e)}
    res = service.stage_import(db, user_id, src, extracted, method=method, dedup_mode=dedup_mode)
    return {"source_id": src.id, "entries": res}


def import_file(db, user_id: str, name: str, data: bytes, kind: str = "cv", **kw) -> dict:
    if not data:
        raise AppError("The uploaded file is empty", code="file_empty", status=422, hint="Choose the file again.")
    try:
        text = parse_bytes(name, data)
    except Exception as e:
        raise AppError(f"Could not read '{name}'", code="file_unreadable", status=422,
                       hint="The file may be corrupt or password protected. Supported: PDF, DOCX, TXT, MD.",
                       details={"reason": f"{type(e).__name__}: {str(e)[:200]}"}) from e
    if len(text.strip()) < 20:
        raise AppError(f"No readable text found in '{name}'", code="file_no_text", status=422,
                       hint="Scanned PDFs are images; export the CV as a text PDF or paste the text instead.")
    return import_text(db, user_id, name, text, kind, raw=data, **kw)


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


def _facts_only(r: RepoInfo) -> list[tuple[ExtractedEntry, list[str], list[str]]]:
    """Entry built from GitHub metadata alone, used when there is no README worth reading."""
    title = r.name if len(r.name) >= 5 else f"{r.name} repository"
    e = _apply_repo_facts(ExtractedEntry(title=title, kind="project", description=r.description or "",
                                         span=r.description or r.name), r)
    return [(e, missing_fields(e), [])]


def import_github(db, user_id: str, username: str, limit: int = 12) -> dict:
    repos = fetch_repos(username, limit)
    all_res, errors, skipped, saved_calls = [], [], [], 0
    for r in repos:
        text = r.as_text()
        if _already_imported(db, user_id, sha256(text.encode())):
            skipped.append(r.name)
            continue
        src = service.add_source(db, user_id, "repo", r.url, text)
        if len(r.readme.strip()) < 80:
            ex = _facts_only(r)
            saved_calls += 1
        else:
            try:
                ex = extract_entries(text, "repo")
            except LLMError as e:
                errors.append({"repo": r.name, **_error_payload(e)})
                db.commit()
                continue
            ex = ex[:1]  # one repository = one project entry
            if not ex:
                ex = _facts_only(r)
        items = [(_apply_repo_facts(e, r), miss, rej) for e, miss, rej in ex]
        all_res += service.stage_import(db, user_id, src, items)
    return {"entries": all_res, "errors": errors, "repos": len(repos), "skipped_unchanged": skipped,
            "model_calls_saved": saved_calls + len(skipped)}
