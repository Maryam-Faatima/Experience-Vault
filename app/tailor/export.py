"""CV export to DOCX and PDF from an audited CV result (only supported bullets are included)."""
from __future__ import annotations

import io


def _dates(s: dict) -> str:
    return f"{s.get('start') or ''} - {s.get('end') or 'present'}" if s.get("start") else ""


def to_docx(name: str, cv: dict) -> bytes:
    import docx
    d = docx.Document()
    d.add_heading(name, 0)
    if cv.get("summary"):
        d.add_paragraph(cv["summary"])
    if cv.get("verified_skills"):
        d.add_heading("Skills", 1)
        d.add_paragraph(", ".join(cv["verified_skills"]))
    d.add_heading("Experience and Projects", 1)
    for s in cv["sections"]:
        p = d.add_paragraph()
        p.add_run(s["title"]).bold = True
        extra = " | ".join(x for x in [s.get("role"), s.get("organisation"), _dates(s)] if x)
        if extra:
            p.add_run("  " + extra)
        for b in s["bullets"]:
            d.add_paragraph(b, style="List Bullet")
    buf = io.BytesIO()
    d.save(buf)
    return buf.getvalue()


def to_pdf(name: str, cv: dict) -> bytes:
    from reportlab.lib.pagesizes import A4
    from reportlab.lib.styles import getSampleStyleSheet
    from reportlab.platypus import ListFlowable, ListItem, Paragraph, SimpleDocTemplate, Spacer
    from xml.sax.saxutils import escape
    st = getSampleStyleSheet()
    buf = io.BytesIO()
    doc = SimpleDocTemplate(buf, pagesize=A4, title=name)
    flow = [Paragraph(escape(name), st["Title"])]
    if cv.get("summary"):
        flow += [Paragraph(escape(cv["summary"]), st["BodyText"]), Spacer(1, 8)]
    if cv.get("verified_skills"):
        flow += [Paragraph("Skills", st["Heading2"]), Paragraph(escape(", ".join(cv["verified_skills"])), st["BodyText"])]
    flow.append(Paragraph("Experience and Projects", st["Heading2"]))
    for s in cv["sections"]:
        extra = " | ".join(x for x in [s.get("role"), s.get("organisation"), _dates(s)] if x)
        flow.append(Paragraph(f"<b>{escape(s['title'])}</b>  {escape(extra)}", st["BodyText"]))
        flow.append(ListFlowable([ListItem(Paragraph(escape(b), st["BodyText"])) for b in s["bullets"]], bulletType="bullet"))
        flow.append(Spacer(1, 6))
    doc.build(flow)
    return buf.getvalue()
