"""CV export to DOCX and PDF from an audited CV result (only supported bullets are included).

Layout, top to bottom: name, contact line, summary, skills, experience, projects, education, certificates, honors and awards.
Old saved CV versions that have no education/certificates/skills keys still export (missing keys are skipped).
"""
from __future__ import annotations

import io
from xml.sax.saxutils import escape

FONT_DOCX = "Cambria"
FONT_PDF = "Times-Roman"
FONT_PDF_BOLD = "Times-Bold"
FONT_PDF_ITALIC = "Times-Italic"


def _dates(s: dict) -> str:
    if not s.get("start") and not s.get("end"):
        return ""
    return f"{s.get('start') or ''} - {s.get('end') or 'present'}".strip(" -")


def contact_line(profile: dict | None) -> str:
    """One line: email | phone | city | links. Empty fields are skipped."""
    p = profile or {}
    parts = [p.get("email"), p.get("phone"), p.get("city"), p.get("linkedin"), p.get("github"), p.get("website")]
    return "  |  ".join(x.strip() for x in parts if x and x.strip())


def _groups(cv: dict) -> list[tuple[str, list[dict]]]:
    """Experience (work) and Projects are separate headings; anything else goes with Projects."""
    secs = cv.get("sections") or []
    work = [s for s in secs if s.get("kind") == "work"]
    rest = [s for s in secs if s.get("kind") != "work"]
    out = []
    if work:
        out.append(("Experience", work))
    if rest:
        out.append(("Projects", rest))
    return out


def _skills(cv: dict) -> list[str]:
    return cv.get("skills") or cv.get("verified_skills") or []


def _head(s: dict) -> tuple[str, str]:
    """Bold part and the lighter detail line for one entry."""
    detail = " | ".join(x for x in [s.get("role"), s.get("organisation"), _dates(s)] if x)
    return s.get("title") or "", detail


def to_docx(name: str, cv: dict, profile: dict | None = None) -> bytes:
    import docx
    from docx.shared import Pt

    d = docx.Document()
    base = d.styles["Normal"]
    base.font.name = FONT_DOCX
    base.font.size = Pt(10.5)
    d.add_heading(name, 0)
    line = contact_line(profile)
    if line:
        d.add_paragraph(line)
    if cv.get("summary"):
        d.add_paragraph(cv["summary"])
    if _skills(cv):
        d.add_heading("Skills", 1)
        d.add_paragraph(", ".join(_skills(cv)))
    for heading, secs in _groups(cv):
        d.add_heading(heading, 1)
        for s in secs:
            title, detail = _head(s)
            p = d.add_paragraph()
            p.add_run(title).bold = True
            if detail:
                p.add_run("  " + detail)
            for b in s.get("bullets", []):
                d.add_paragraph(b, style="List Bullet")
    for heading, key in (("Education", "education"), ("Certificates", "certificates"), ("Honors and Awards", "awards")):
        if cv.get(key):
            d.add_heading(heading, 1)
            for s in cv[key]:
                title, detail = _head(s)
                p = d.add_paragraph()
                p.add_run(title).bold = True
                if detail:
                    p.add_run("  " + detail)
    for sec in cv.get("extra_sections") or []:
        d.add_heading(sec["heading"], 1)
        for s in sec["items"]:
            title, detail = _head(s)
            if title.strip().lower() != sec["heading"].strip().lower():
                p = d.add_paragraph()
                p.add_run(title).bold = True
                if detail:
                    p.add_run("  " + detail)
            if s.get("description"):
                d.add_paragraph(s["description"])
    buf = io.BytesIO()
    d.save(buf)
    return buf.getvalue()


def to_pdf(name: str, cv: dict, profile: dict | None = None) -> bytes:
    from reportlab.lib import colors
    from reportlab.lib.pagesizes import A4
    from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
    from reportlab.lib.units import mm
    from reportlab.platypus import HRFlowable, ListFlowable, ListItem, Paragraph, SimpleDocTemplate, Spacer

    st = getSampleStyleSheet()
    body = ParagraphStyle("body", parent=st["BodyText"], fontName=FONT_PDF, fontSize=10.5, leading=14)
    title = ParagraphStyle("title", parent=st["Title"], fontName=FONT_PDF_BOLD, fontSize=22, leading=26, alignment=0,
                           spaceAfter=2)
    contact = ParagraphStyle("contact", parent=body, fontName=FONT_PDF_ITALIC, textColor=colors.HexColor("#555555"))
    h = ParagraphStyle("h", parent=st["Heading2"], fontName=FONT_PDF_BOLD, fontSize=12.5, leading=15, spaceBefore=10,
                       spaceAfter=2, textColor=colors.HexColor("#2c3e50"))
    buf = io.BytesIO()
    doc = SimpleDocTemplate(buf, pagesize=A4, title=name, leftMargin=18 * mm, rightMargin=18 * mm,
                            topMargin=16 * mm, bottomMargin=16 * mm)

    def heading(text: str) -> list:
        return [Paragraph(escape(text), h),
                HRFlowable(width="100%", thickness=0.6, color=colors.HexColor("#c9bda5"), spaceAfter=4)]

    def entry_head(s: dict):
        t, detail = _head(s)
        txt = f"<b>{escape(t)}</b>" + (f"  <i>{escape(detail)}</i>" if detail else "")
        return Paragraph(txt, body)

    flow = [Paragraph(escape(name), title)]
    line = contact_line(profile)
    if line:
        flow.append(Paragraph(escape(line), contact))
    flow.append(Spacer(1, 4))
    if cv.get("summary"):
        flow += [Paragraph(escape(cv["summary"]), body), Spacer(1, 4)]
    if _skills(cv):
        flow += heading("Skills") + [Paragraph(escape(", ".join(_skills(cv))), body)]
    for head, secs in _groups(cv):
        flow += heading(head)
        for s in secs:
            flow.append(entry_head(s))
            if s.get("bullets"):
                flow.append(ListFlowable([ListItem(Paragraph(escape(b), body)) for b in s["bullets"]],
                                         bulletType="bullet", leftIndent=14))
            flow.append(Spacer(1, 5))
    for head, key in (("Education", "education"), ("Certificates", "certificates"), ("Honors and Awards", "awards")):
        if cv.get(key):
            flow += heading(head)
            for s in cv[key]:
                flow += [entry_head(s), Spacer(1, 3)]
    for sec in cv.get("extra_sections") or []:
        flow += heading(sec["heading"])
        for s in sec["items"]:
            if _head(s)[0].strip().lower() != sec["heading"].strip().lower():
                flow.append(entry_head(s))
            if s.get("description"):
                flow.append(Paragraph(escape(s["description"]), body))
            flow.append(Spacer(1, 3))
    doc.build(flow)
    return buf.getvalue()
