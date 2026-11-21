"""Document parsing (deterministic): PDF, DOCX, plain text -> text with page markers."""
from __future__ import annotations

import hashlib
import io
import re


def sha256(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def parse_pdf(data: bytes) -> str:
    import pymupdf
    doc = pymupdf.open(stream=data, filetype="pdf")
    pages = []
    for i, page in enumerate(doc, start=1):
        pages.append(f"[page {i}]\n{page.get_text('text')}")
    return "\n".join(pages)


def parse_docx(data: bytes) -> str:
    import docx
    d = docx.Document(io.BytesIO(data))
    parts = [p.text for p in d.paragraphs]
    for t in d.tables:
        for row in t.rows:
            parts.append(" | ".join(c.text for c in row.cells))
    return "[page 1]\n" + "\n".join(parts)


def parse_bytes(name: str, data: bytes) -> str:
    low = name.lower()
    if low.endswith(".pdf"):
        text = parse_pdf(data)
    elif low.endswith(".docx"):
        text = parse_docx(data)
    else:
        text = "[page 1]\n" + data.decode("utf-8", errors="replace")
    return clean(text)


def clean(text: str) -> str:
    text = text.replace("\r", "")
    text = re.sub(r"[ \t]+", " ", text)
    text = re.sub(r"\n{3,}", "\n\n", text)
    return text.strip()


def redact_contacts(text: str) -> str:
    """Remove emails and phone numbers before text is sent to an external model."""
    text = re.sub(r"[\w.+-]+@[\w-]+\.[\w.-]+", "[email]", text)
    text = re.sub(r"(?<!\d)(\+?\d[\d\s().-]{8,}\d)(?!\d)", "[phone]", text)
    return text
