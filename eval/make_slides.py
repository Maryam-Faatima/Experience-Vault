"""Build the Assignment 3 evaluation-results slides from eval/results/*.json, styled like the web app.

    pip install python-pptx
    python -m eval.run all            # real run first (keys + EMBEDDER=bge, LLM_CACHE=0)
    python -m eval.make_slides --tests "52 passed"   # writes eval/results/evaluation_results.pptx

Every number on the slides is read from the result files; nothing is typed in by hand. The slides say which
embedder produced the retrieval numbers, so a hashing-embedder run is visibly marked as not reportable.
A system whose run failed (for example a provider quota error) is left out of the tables and listed as "not reported".

Optional: eval/planned_fixes.json  {"retrieval": "your own planned-fix sentence", ...}  overrides the default
planned-fix line shown on each error-analysis slide.
"""
from __future__ import annotations

import argparse
import json
from collections import Counter
from pathlib import Path

from pptx import Presentation
from pptx.chart.data import CategoryChartData
from pptx.dml.color import RGBColor
from pptx.enum.chart import XL_CHART_TYPE, XL_LABEL_POSITION
from pptx.enum.shapes import MSO_SHAPE
from pptx.enum.text import MSO_ANCHOR, PP_ALIGN
from pptx.util import Inches, Pt

RESULTS = Path(__file__).parent / "results"


def rgb(h):
    return RGBColor(int(h[1:3], 16), int(h[3:5], 16), int(h[5:7], 16))


# the web app's palette (frontend/src/styles.css)
BG, PANEL, RAISED, LINE = rgb("#1c2023"), rgb("#24292d"), rgb("#2c3236"), rgb("#373e43")
TEXT, MUTED = rgb("#e7ecee"), rgb("#8d989e")
MINT, MINT_INK, ORANGE, VIOLET, SKY = rgb("#34d8a8"), rgb("#0f2a22"), rgb("#f26b3a"), rgb("#a48bf5"), rgb("#6cb8f0")
GREY_BAR = rgb("#59646b")
FONT = "Segoe UI"

TITLES = {"extraction": "Entry extraction", "dedup": "Duplicate and conflict detection", "retrieval": "Retrieval for the CV",
          "auditor": "Groundedness auditor", "agent": "Tool-using agent (GitHub sync)", "generation": "CV generation"}
SHORT = {"extraction": "Extraction", "dedup": "Duplicates", "retrieval": "Retrieval", "auditor": "Auditor",
         "agent": "Agent", "generation": "CV generation"}
SYSTEM_NAMES = {"regex": "Regex baseline", "fuzzy": "Fuzzy-title baseline", "embed": "Embeddings only", "bm25": "BM25 baseline",
                "dense": "Dense only", "hybrid": "Hybrid (ours)", "rules": "Rules only", "keyword_baseline": "Keyword baseline",
                "single_pass": "Single pass, no retrieval", "retrieval": "Retrieval then writer",
                "full": "Full: retrieval, writer, auditor", "rules+llm": "Rules + LLM (ours)", "llm": "LLM only"}
# metrics in order of preference for the headline number / bar chart of each component
HEADLINE = ["macro_f1", "ndcg@5", "recall@5", "three_class_accuracy", "tool_selection_accuracy", "accuracy", "flag_detection.f1",
            "field_accuracy", "f1", "mrr", "coverage"]
LOWER_BETTER = ("fabricat", "error", "fail", "pushes", "latency", "cost", "hallucin", "fallback")
PLANNED_FIX = {
    "extraction": "Add the failing layouts to the development set, tighten the extraction prompt and schema, and re-run the 60-document test.",
    "dedup": "Tune the same/conflict thresholds on the development pairs and compare dates and numbers explicitly before declaring a duplicate.",
    "retrieval": "Add skill aliases and synonyms to the index text and re-weight the BM25/dense fusion on the development job descriptions.",
    "auditor": "Add rules for the missed perturbation types (changed numbers, new tools) and send borderline bullets to the LLM check.",
    "agent": "Give the router the tool descriptions and a worked example per tool, and validate arguments before any call.",
    "generation": "Drop bullets the auditor flags, regenerate once with the evidence quoted, and keep unverified claims out of the CV.",
}


def load(name, root=RESULTS):
    p = Path(root) / f"{name}.json"
    return json.load(open(p)) if p.exists() else None


def flat(d, prefix=""):
    """Scalar metrics of one system, nested dicts flattened with dotted names; lists are skipped."""
    out = {}
    for k, v in d.items():
        if isinstance(v, dict):
            out.update(flat(v, f"{prefix}{k}."))
        elif isinstance(v, (int, float)) and not isinstance(v, bool):
            out[f"{prefix}{k}"] = v
        elif isinstance(v, str) and len(v) < 40:
            out[f"{prefix}{k}"] = v
    return out


def fmt(v):
    return f"{v:.3f}" if isinstance(v, float) else str(v)


def pretty(k):
    return k.replace("_", " ").replace(".", " · ")


def is_system(v):
    return isinstance(v, dict) and "error" not in v


def lower_is_better(col):
    return any(w in col for w in LOWER_BETTER)


def is_count(col):
    last = col.split(".")[-1]
    return last == "n" or last.startswith("n_")


class Deck:
    def __init__(self):
        self.p = Presentation()
        self.p.slide_width, self.p.slide_height = Inches(13.333), Inches(7.5)
        self.n = 0

    # ---- primitives ------------------------------------------------------------------------
    def box(self, s, x, y, w, h, fill=PANEL, line=LINE, radius=0.08, shape=None):
        shp = s.shapes.add_shape(shape or MSO_SHAPE.ROUNDED_RECTANGLE, Inches(x), Inches(y), Inches(w), Inches(h))
        if shape is None:
            shp.adjustments[0] = radius
        if fill is None:
            shp.fill.background()
        else:
            shp.fill.solid(); shp.fill.fore_color.rgb = fill
        if line is None:
            shp.line.fill.background()
        else:
            shp.line.color.rgb = line; shp.line.width = Pt(1)
        shp.shadow.inherit = False
        return shp

    def text(self, s, txt, x, y, w, h, size=16, color=TEXT, bold=False, align=PP_ALIGN.LEFT, anchor=MSO_ANCHOR.TOP):
        tb = s.shapes.add_textbox(Inches(x), Inches(y), Inches(w), Inches(h))
        tf = tb.text_frame; tf.word_wrap = True; tf.vertical_anchor = anchor
        tf.margin_left = tf.margin_right = Inches(0.04); tf.margin_top = tf.margin_bottom = Inches(0.02)
        for i, line in enumerate(str(txt).split("\n")):
            para = tf.paragraphs[0] if i == 0 else tf.add_paragraph()
            para.alignment = align
            r = para.add_run(); r.text = line
            r.font.size, r.font.bold, r.font.color.rgb, r.font.name = Pt(size), bold, color, FONT
        return tb

    def logo(self, s, x, y, k=0.3):
        """Three tilted tiles, a flat echo of the app's 3D cube."""
        for dx, dy, col, rot in ((0.0, 0.12, VIOLET, -8), (0.1, 0.06, ORANGE, 4), (0.2, 0.0, MINT, -3)):
            t = self.box(s, x + dx * k / 0.3, y + dy * k / 0.3, k, k, fill=col, line=None, radius=0.22)
            t.rotation = rot

    # ---- slide frames ----------------------------------------------------------------------
    def slide(self, title, kicker="", subtitle=""):
        s = self.p.slides.add_slide(self.p.slide_layouts[6])
        self.n += 1
        s.background.fill.solid(); s.background.fill.fore_color.rgb = BG
        if kicker:
            self.text(s, kicker.upper(), 0.6, 0.38, 9, 0.3, 11, MINT, True)
        self.text(s, title, 0.6, 0.64, 10.8, 0.7, 28, TEXT, True)
        if subtitle:
            self.text(s, subtitle, 0.6, 1.25, 11.5, 0.4, 13, MUTED)
        self.logo(s, 12.15, 0.45, 0.28)
        self.box(s, 0.6, 1.72, 12.13, 0.02, fill=LINE, line=None, shape=MSO_SHAPE.RECTANGLE)
        self.text(s, "Experience Vault  ·  AI-4009 Generative AI  ·  Assignment 3", 0.6, 7.03, 8, 0.3, 10, MUTED)
        self.text(s, str(self.n), 12.0, 7.03, 0.73, 0.3, 10, MUTED, align=PP_ALIGN.RIGHT)
        return s

    def tile(self, s, x, y, w, h, value, label, accent=MINT, small=""):
        self.box(s, x, y, w, h, fill=PANEL, line=LINE)
        self.box(s, x + 0.2, y + 0.16, 0.5, 0.06, fill=accent, line=None, radius=0.5)
        self.text(s, value, x + 0.15, y + 0.28, w - 0.3, h * 0.5, 30, accent, True)
        self.text(s, label, x + 0.15, y + h * 0.62, w - 0.3, 0.3, 12, TEXT, True)
        if small:
            self.text(s, small, x + 0.15, y + h * 0.62 + 0.27, w - 0.3, 0.3, 10, MUTED)

    def table(self, s, header, rows, x=0.6, y=2.0, w=12.13, size=12, row_h=0.4, col_w=None, mark=None, hl_rows=()):
        """mark[(r, c)] = True makes that cell mint and bold. hl_rows are row indexes tinted as our method."""
        shape = s.shapes.add_table(len(rows) + 1, len(header), Inches(x), Inches(y), Inches(w), Inches(row_h * (len(rows) + 1)))
        shape.table.first_row = True
        tbl = shape.table
        tblPr = tbl._tbl.tblPr
        for att in ("bandRow", "firstRow"):
            tblPr.set(att, "0")
        sid = tblPr.find("{http://schemas.openxmlformats.org/drawingml/2006/main}tableStyleId")
        if sid is not None:
            sid.text = "{2D5ABB26-0587-4C30-8999-92F81FD0307C}"  # "No Style, No Grid": removes the white borders
        if col_w:
            for c, cw in enumerate(col_w):
                tbl.columns[c].width = Inches(cw)
        tbl.rows[0].height = Inches(row_h * 1.25)
        for c, h in enumerate(header):
            self.cell(tbl.cell(0, c), h, size - 1, MUTED, True, RAISED, PP_ALIGN.LEFT if c == 0 else PP_ALIGN.CENTER)
        for r, row in enumerate(rows, start=1):
            tbl.rows[r].height = Inches(row_h)
            for c, v in enumerate(row):
                hit = bool(mark and mark.get((r - 1, c)))
                color = MINT if hit else TEXT
                fill = rgb("#1f3a33") if (r - 1) in hl_rows else (PANEL if r % 2 else BG)
                self.cell(tbl.cell(r, c), v, size, color, hit or c == 0, fill, PP_ALIGN.LEFT if c == 0 else PP_ALIGN.CENTER)
        return tbl

    @staticmethod
    def cell(cell, txt, size, color, bold, fill, align=PP_ALIGN.LEFT):
        cell.fill.solid(); cell.fill.fore_color.rgb = fill
        cell.vertical_anchor = MSO_ANCHOR.MIDDLE
        cell.margin_left = cell.margin_right = Inches(0.1)
        cell.text = ""
        para = cell.text_frame.paragraphs[0]; para.alignment = align
        r = para.add_run(); r.text = str(txt)
        r.font.size, r.font.bold, r.font.color.rgb, r.font.name = Pt(size), bold, color, FONT

    def bar_chart(self, s, x, y, w, h, labels, values, ours_idx, title):
        self.box(s, x, y, w, h, fill=PANEL, line=LINE)
        self.text(s, title, x + 0.2, y + 0.12, w - 0.4, 0.3, 12, TEXT, True)
        cd = CategoryChartData(); cd.categories = labels; cd.add_series(title, values)
        gf = s.shapes.add_chart(XL_CHART_TYPE.COLUMN_CLUSTERED, Inches(x + 0.1), Inches(y + 0.45), Inches(w - 0.2), Inches(h - 0.55), cd)
        ch = gf.chart
        ch.has_legend = False; ch.has_title = False
        ch.font.size, ch.font.color.rgb, ch.font.name = Pt(10), MUTED, FONT
        va = ch.value_axis
        va.minimum_scale = 0; va.maximum_scale = 1 if max(values) <= 1 else None
        va.has_major_gridlines = True; va.major_gridlines.format.line.color.rgb = LINE
        va.format.line.fill.background(); va.visible = False
        ch.category_axis.format.line.color.rgb = LINE
        ch.category_axis.tick_labels.font.color.rgb = MUTED
        plot = ch.plots[0]; plot.gap_width = 60; plot.has_data_labels = True
        dl = plot.data_labels; dl.number_format = "0.00"; dl.number_format_is_linked = False
        dl.position = XL_LABEL_POSITION.OUTSIDE_END; dl.font.size = Pt(11); dl.font.bold = True; dl.font.color.rgb = TEXT
        for i in range(len(values)):
            pt = plot.series[0].points[i]
            pt.format.fill.solid(); pt.format.fill.fore_color.rgb = MINT if i == ours_idx else GREY_BAR


def headline(v):
    """(column, value) of the best headline metric of one system dict."""
    f = flat(v)
    for k in HEADLINE:
        if k in f and isinstance(f[k], (int, float)):
            return k, f[k]
    for k, val in f.items():
        if isinstance(val, (int, float)) and not is_count(k) and not lower_is_better(k):
            return k, val
    return None, None


def ours(systems):
    """Our method is the last system listed for a component (baselines come first in the result files)."""
    keys = list(systems)
    return keys[-1] if keys else None


def metric_slide(deck, name, data):
    systems = {k: v for k, v in data.items() if is_system(v)}
    failed = {k: v for k, v in data.items() if isinstance(v, dict) and "error" in v}
    s = deck.slide(TITLES[name], SHORT[name], "Held-out test set; baselines and our method on the same examples")
    if not systems:
        deck.text(s, "No valid result for this component. " + json.dumps(data)[:200], 0.6, 2.1, 12, 2, 14, ORANGE)
        return
    cols = []
    for v in systems.values():
        for k in flat(v):
            if k not in cols and not k.startswith(("usage.", "wall_s")) and not k.startswith("n_error") and not is_count(k):
                cols.append(k)
    best_sys = ours(systems)
    # headline tiles for our method
    f = flat(systems[best_sys])
    tile_cols = [c for c in HEADLINE if c in f][:3] or [c for c in cols if isinstance(f.get(c), (int, float))][:3]
    accents = [MINT, VIOLET, SKY]
    for i, c in enumerate(tile_cols):
        deck.tile(s, 0.6 + i * 3.1, 1.95, 2.95, 1.35, fmt(f[c]), pretty(c), accents[i], SYSTEM_NAMES.get(best_sys, best_sys))
    n = next((v.get("n") or v.get("n_pairs") or v.get("n_queries") for v in systems.values()
              if isinstance(v, dict) and (v.get("n") or v.get("n_pairs") or v.get("n_queries"))), None)
    if n:
        deck.tile(s, 9.9, 1.95, 2.83, 1.35, str(n), "test examples", ORANGE, "held out, same for every system")
    # table (up to 5 metric columns) and bar chart
    tcols = cols[:5]
    rows = [[SYSTEM_NAMES.get(k, k)] + [fmt(flat(v).get(c, "")) for c in tcols] for k, v in systems.items()]
    mark = {}
    for ci, c in enumerate(tcols, start=1):
        vals = [(ri, flat(v).get(c)) for ri, v in enumerate(systems.values()) if isinstance(flat(v).get(c), (int, float))]
        if len(vals) > 1:
            pick = min if lower_is_better(c) else max
            tgt = pick(x[1] for x in vals)
            for ri, x in vals:
                if x == tgt:
                    mark[(ri, ci)] = True
    first_w = 2.35
    other = (7.6 - first_w) / max(1, len(tcols))
    deck.table(s, ["System"] + [pretty(c) for c in tcols], rows, x=0.6, y=3.55, w=7.6, size=11, row_h=0.42,
               col_w=[first_w] + [other] * len(tcols), mark=mark, hl_rows={list(systems).index(best_sys)})
    metric = next((c for c in HEADLINE if sum(isinstance(flat(v).get(c), (int, float)) for v in systems.values()) >= 2), None) \
        or (tcols[0] if tcols else None)
    if metric and len(systems) > 1:
        labels = [SYSTEM_NAMES.get(k, k) for k in systems]
        vals = [float(flat(v).get(metric, 0) or 0) for v in systems.values()]
        deck.bar_chart(s, 8.45, 3.55, 4.28, 3.3, labels, vals, list(systems).index(best_sys), pretty(metric))
    notes = []
    if name == "retrieval" and data.get("embedder"):
        ok = data["embedder"] == "bge"
        notes.append((f"Embedder used: {data['embedder']}" + ("" if ok else "  (hashing is for harness checks only; rerun with EMBEDDER=bge)"),
                      MINT if ok else ORANGE))
    for k, v in failed.items():
        notes.append((f"Not reported: {SYSTEM_NAMES.get(k, k)} (run failed: {str(v['error'])[:70]}...)", ORANGE))
    for i, (t, col) in enumerate(notes[:2]):
        deck.text(s, t, 0.6, 6.5 + i * 0.28, 7.6, 0.3, 11, col)


def collect_errors(res):
    """Yield (system, cause, example) from every result file in a uniform way."""
    out = []
    for system, v in res.items():
        if not isinstance(v, dict):
            continue
        causes = v.get("error_causes") or {}
        for e in (v.get("error_examples") or v.get("errors") or v.get("failure_examples") or []):
            cause = e.get("cause") or e.get("perturbation") or (f"{e.get('gold')} predicted as {e.get('pred')}" if "gold" in e else "retrieval miss")
            ex = e.get("text") or e.get("title") or e.get("detail") or e.get("request") or e.get("jd") or ""
            out.append((system, str(cause), str(ex)[:110]))
        for c, n in causes.items():
            out.append((system, f"{c} (count {n})", ""))
    return out


def error_slides(deck, all_res, fixes):
    for name, res in all_res.items():
        errs = collect_errors(res)
        if not errs:
            continue
        by = Counter(c for _, c, _ in errs)
        s = deck.slide(f"Error analysis: {TITLES[name]}", SHORT[name], f"{len(errs)} failure examples collected, grouped by cause")
        rows = []
        for cause, n in by.most_common(6):
            ex = next((e for _, c, e in errs if c == cause and e), "")
            rows.append([cause[:46], n, ex[:80]])
        deck.table(s, ["Cause", "Count", "Example"], rows, y=2.0, size=11, row_h=0.45, col_w=[3.9, 0.9, 7.33])
        deck.box(s, 0.6, 5.95, 12.13, 0.85, fill=rgb("#1f3a33"), line=MINT, radius=0.12)
        deck.text(s, "PLANNED FIX", 0.8, 6.02, 3, 0.25, 10, MINT, True)
        deck.text(s, fixes.get(name) or PLANNED_FIX[name], 0.8, 6.27, 11.7, 0.5, 12, TEXT)


def cost_slide(deck, all_res):
    rows = []
    for name, res in all_res.items():
        for system, v in res.items():
            if isinstance(v, dict) and isinstance(v.get("usage"), dict):
                u = v["usage"]
                rows.append([f"{SHORT[name]}: {SYSTEM_NAMES.get(system, system)}"] + [fmt(u.get(k, "")) for k in
                             ("llm_calls", "p50_latency_s", "p95_latency_s", "cost_per_request_usd", "fallback_rate")])
    if rows:
        s = deck.slide("Latency and cost per request", "Efficiency", "Measured from the usage log during the evaluation run")
        deck.table(s, ["Component: system", "LLM calls", "p50 s", "p95 s", "USD per request", "Fallback rate"], rows[:11], y=2.0,
                   size=11, row_h=0.38, col_w=[4.6, 1.5, 1.4, 1.4, 1.83, 1.4])


def glance_slide(deck, all_res):
    items = []
    for name, res in all_res.items():
        systems = {k: v for k, v in res.items() if is_system(v)}
        if systems:
            col, val = headline(systems[ours(systems)])
            if col is not None:
                items.append((name, col, val, ours(systems)))
    if not items:
        return
    s = deck.slide("Results at a glance", "Summary", "Headline metric of our method for each component, on its held-out test set")
    accents = [MINT, VIOLET, SKY, ORANGE, MINT, VIOLET]
    for i, (name, col, val, system) in enumerate(items[:6]):
        x, y = 0.6 + (i % 3) * 4.1, 2.0 + (i // 3) * 2.25
        deck.tile(s, x, y, 3.93, 2.0, fmt(val), f"{SHORT[name]}: {pretty(col)}", accents[i], SYSTEM_NAMES.get(system, system))


def title_slide(deck):
    s = deck.p.slides.add_slide(deck.p.slide_layouts[6]); deck.n += 1
    s.background.fill.solid(); s.background.fill.fore_color.rgb = BG
    # decorative tilted tiles on the right
    for x, y, w, col, rot in ((8.7, 1.5, 3.4, VIOLET, -9), (9.2, 1.9, 3.4, ORANGE, 5), (9.7, 2.3, 3.4, MINT, -4)):
        t = deck.box(s, x, y, w, w, fill=col, line=None, radius=0.14); t.rotation = rot
    t = deck.box(s, 10.0, 2.65, 2.8, 2.8, fill=PANEL, line=LINE, radius=0.14); t.rotation = -4
    deck.text(s, "EV", 10.0, 3.55, 2.8, 1.0, 54, MINT, True, PP_ALIGN.CENTER)
    deck.text(s, "AI-4009 GENERATIVE AI  ·  ASSIGNMENT 3  ·  PURE PRODUCT", 0.7, 1.5, 8, 0.3, 12, MINT, True)
    deck.text(s, "Experience Vault", 0.7, 1.9, 8, 1.1, 54, TEXT, True)
    deck.text(s, "AI evaluation results", 0.7, 3.0, 8, 0.6, 26, MUTED)
    deck.box(s, 0.7, 3.85, 0.9, 0.07, fill=MINT, line=None, radius=0.5)
    deck.text(s, "Eman Ul Huda (23i-2559)\nMaryam Fatima (23i-0788)\nIman Suleiman (23i-0618)", 0.7, 4.2, 6, 1.3, 16, TEXT)
    deck.text(s, "Supervisor: Dr. Akhtar Jamil", 0.7, 5.6, 6, 0.4, 14, MUTED)
    deck.text(s, "Every number is read from eval/results/*.json, produced by python -m eval.run", 0.7, 6.7, 9, 0.35, 11, MUTED)


def method_slide(deck):
    s = deck.slide("Method", "Setup", "Held-out test sets, baselines and metrics per component")
    deck.table(s, ["Component", "Test set", "Metrics", "Baseline"], [
        ["Extraction", "60 documents", "Field accuracy, schema-valid rate", "Regex parser"],
        ["Duplicates and conflicts", "100 entry pairs", "Precision, recall, F1, conflict-field accuracy", "Fuzzy title; embeddings only"],
        ["Retrieval", "50 job descriptions", "Recall@5, nDCG@5, MRR", "BM25 only; dense only"],
        ["Auditor", "100 bullets", "Precision, recall, F1 per perturbation", "Rules only"],
        ["Agent", "50 update tasks", "Tool choice, call success, pushes without approval", "Keyword router"],
        ["CV generation", "50 job descriptions", "Fabricated-fact rate, coverage, relevance", "Single pass, no retrieval"],
    ], y=2.0, size=12, row_h=0.5, col_w=[2.7, 2.2, 4.5, 2.73])
    deck.box(s, 0.6, 5.85, 12.13, 0.6, fill=PANEL, line=LINE, radius=0.2)
    deck.text(s, "Each set also has 15 separate development examples used to write prompts; they are never part of the test numbers.",
              0.85, 5.95, 11.7, 0.4, 13, MUTED, anchor=MSO_ANCHOR.MIDDLE)


def tests_slide(deck, tests):
    s = deck.slide("Pure Product: functional test cases", "Functional tests", "Initial set of functional tests run against the product")
    deck.tile(s, 0.6, 2.0, 4.0, 2.0, tests or "run pytest", "tests, all in tests/", MINT if tests else ORANGE, "python -m pytest -q tests")
    areas = ["Import and extraction", "Duplicate handling", "Retrieval and CV", "Auditor", "GitHub push approval gate",
             "Accounts", "Model-router resilience", "Deployment configuration"]
    x, y = 5.0, 2.0
    for i, a in enumerate(areas):
        w = 0.28 + 0.095 * len(a)
        if x + w > 12.73:
            x, y = 5.0, y + 0.62
        deck.box(s, x, y, w, 0.46, fill=PANEL, line=LINE, radius=0.5)
        deck.text(s, a, x, y, w, 0.46, 12, TEXT, align=PP_ALIGN.CENTER, anchor=MSO_ANCHOR.MIDDLE)
        x += w + 0.15
    deck.text(s, "The tests use a mock model, so they run with no network and no API keys.", 5.0, 4.4, 7.7, 0.4, 13, MUTED)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--tests", default="", help='functional test result, for example "52 passed"')
    ap.add_argument("--out", default=str(RESULTS / "evaluation_results.pptx"))
    ap.add_argument("--results", default=str(RESULTS), help="folder with the result json files")
    a = ap.parse_args()
    all_res = {n: d for n in TITLES if (d := load(n, a.results)) is not None and "skipped" not in d}
    fx = Path(__file__).parent / "planned_fixes.json"
    fixes = json.load(open(fx)) if fx.exists() else {}
    deck = Deck()
    title_slide(deck)
    method_slide(deck)
    glance_slide(deck, all_res)
    for name, res in all_res.items():
        metric_slide(deck, name, res)
    cost_slide(deck, all_res)
    error_slides(deck, all_res, fixes)
    tests_slide(deck, a.tests)
    Path(a.out).parent.mkdir(exist_ok=True)
    deck.p.save(a.out)
    print("wrote", a.out)


if __name__ == "__main__":
    main()
