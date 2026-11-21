"""Streamlit frontend for Experience Vault. Talks to the FastAPI backend (API_URL)."""
import os

import httpx
import streamlit as st

API = os.environ.get("API_URL", "http://localhost:8000")
st.set_page_config(page_title="Experience Vault", layout="wide")


def call(method, path, **kw):
    headers = {"X-User-Id": st.session_state.get("user", "demo")}
    try:
        r = httpx.request(method, API + path, headers=headers, timeout=180, **kw)
    except httpx.HTTPError as e:
        st.error(f"Backend not reachable: {e}")
        return None
    if r.status_code >= 400:
        st.error(f"{r.status_code}: {r.text[:300]}")
        return None
    return r.json() if "json" in r.headers.get("content-type", "") else r.content


st.sidebar.title("Experience Vault")
st.session_state["user"] = st.sidebar.text_input("User ID", st.session_state.get("user", "demo"))
page = st.sidebar.radio("Go to", ["1. Import", "2. Vault", "3. Tailor CV", "4. GitHub sync", "5. Usage and audit"])
h = call("GET", "/health")
if h:
    st.sidebar.caption(f"embedder: {h['embedder']} | model: {h['llm_primary']} (fallback {h['llm_fallback']})")

if page.startswith("1"):
    st.header("Import your existing evidence")
    st.write("Upload your CV first. Extracted entries are staged for you to verify; nothing is final until you confirm it.")
    f = st.file_uploader("CV, certificate or README (PDF, DOCX, TXT)", type=["pdf", "docx", "txt", "md"])
    kind = st.selectbox("Type", ["cv", "certificate", "repo", "text"])
    if f and st.button("Extract"):
        out = call("POST", "/import/file", data={"kind": kind}, files={"file": (f.name, f.getvalue())})
        if out:
            st.session_state["last_import"] = out
    txt = st.text_area("...or paste free text")
    if txt and st.button("Extract pasted text"):
        out = call("POST", "/import/text", json={"text": txt, "kind": "text"})
        if out:
            st.session_state["last_import"] = out
    gh = st.text_input("GitHub username (public repositories)")
    if gh and st.button("Import repositories"):
        out = call("POST", "/import/github", json={"username": gh})
        if out:
            st.session_state["last_import"] = out
    res = st.session_state.get("last_import")
    if res:
        if res.get("error"):
            st.warning(res["error"])
        st.subheader("Staged entries")
        st.dataframe(res.get("entries", []))
        st.info("Go to the Vault page to confirm entries, fill missing fields and resolve duplicates or conflicts.")

elif page.startswith("2"):
    st.header("Vault")
    conflicts = call("GET", "/conflicts") or []
    if conflicts:
        st.subheader("Conflicts to resolve")
        for c in conflicts:
            cols = st.columns([2, 2, 2, 1])
            cols[0].write(f"**{c['field']}** (entry {c['entry_id']} vs incoming {c['incoming_id']})")
            cols[1].write(f"Existing: {c['existing']}")
            cols[2].write(f"Incoming: {c['incoming']}")
            pick = cols[3].selectbox("Keep", ["a (existing)", "b (incoming)"], key=f"c{c['id']}")
            if cols[3].button("Merge", key=f"m{c['id']}"):
                call("POST", "/entries/merge", json={"keep_id": c["entry_id"], "incoming_id": c["incoming_id"],
                                                     "resolutions": {c["field"]: pick[0]}})
                st.rerun()
    for status in ("pending", "confirmed"):
        rows = call("GET", f"/entries?status={status}") or []
        st.subheader(f"{status.title()} entries ({len(rows)})")
        for e in rows:
            with st.expander(f"{e['title']} [{e['kind']}] {e.get('start') or '?'} - {e.get('end') or 'present'}"):
                st.write(e["description"])
                st.write("Tech:", ", ".join(e["tech_stack"]), " | Impact:", "; ".join(e["impact"]) or "-")
                if e["missing"]:
                    st.warning("Please verify or add: " + ", ".join(e["missing"]))
                with st.form(f"f{e['id']}"):
                    role = st.text_input("Role", e["role"] or "")
                    org = st.text_input("Organisation", e["organisation"] or "")
                    start = st.text_input("Start (YYYY-MM)", e["start"] or "")
                    impact = st.text_area("Impact (one per line)", "\n".join(e["impact"]))
                    if st.form_submit_button("Save"):
                        call("PATCH", f"/entries/{e['id']}", json={"role": role or None, "organisation": org or None,
                             "start": start or None, "impact": [l for l in impact.split("\n") if l.strip()]})
                        st.rerun()
                if status == "pending" and st.button("Confirm entry", key=f"ok{e['id']}"):
                    call("POST", f"/entries/{e['id']}/confirm")
                    st.rerun()

elif page.startswith("3"):
    st.header("Job-specific CV")
    name = st.text_input("Your name", "Your Name")
    jd = st.text_area("Paste the job description", height=220)
    mode = st.selectbox("Pipeline", ["full", "retrieval", "single_pass"], help="full = retrieval + writer + auditor loop")
    if jd and st.button("Generate"):
        out = call("POST", "/cv/generate", json={"job_description": jd, "mode": mode, "name": name})
        if out:
            st.session_state["cv"] = out
    cv = st.session_state.get("cv")
    if cv:
        st.subheader("CV preview")
        st.write(cv.get("summary", ""))
        for s in cv["sections"]:
            st.markdown(f"**{s['title']}** {s.get('role') or ''} {s.get('organisation') or ''}")
            for b in s["bullets"]:
                st.markdown(f"- {b}")
        st.write("Verified skills:", ", ".join(cv["verified_skills"]) or "-")
        if cv["gaps"]:
            st.info("Gaps (required by the job, not in your vault, so not added): " + ", ".join(cv["gaps"]))
        if cv["warnings"]:
            st.warning("Removed claims (could not be traced to your evidence):")
            st.dataframe(cv["warnings"])
        for fmt in ("pdf", "docx"):
            data = call("GET", f"/cv/{cv['version_id']}/export", params={"fmt": fmt, "name": name})
            if data:
                st.download_button(f"Download {fmt.upper()}", data, file_name=f"cv.{fmt}")

elif page.startswith("4"):
    st.header("GitHub profile README sync (automatic after approval)")
    st.caption("Use a fine-grained token limited to your profile repository (owner/owner) with Contents: read and write.")
    tok = st.text_input("GitHub token", type="password")
    if tok and st.button("Store token (encrypted)"):
        call("POST", "/github/token", json={"token": tok, "note": "profile repo contents:write"})
    owner = st.text_input("GitHub username")
    if owner and st.button("Propose README update"):
        call("POST", "/sync/readme/propose", json={"owner": owner})
    for a in call("GET", "/approvals") or []:
        with st.expander(f"Request {a['id']} - {a['target']} - {a['status']}", expanded=a["status"] == "pending"):
            st.code(a["diff"] or "(no change)", language="diff")
            c1, c2, c3 = st.columns(3)
            if a["status"] == "pending":
                if c1.button("Approve this diff", key=f"a{a['id']}"):
                    call("POST", f"/approvals/{a['id']}/decide", json={"approve": True}); st.rerun()
                if c2.button("Reject", key=f"r{a['id']}"):
                    call("POST", f"/approvals/{a['id']}/decide", json={"approve": False}); st.rerun()
            if a["status"] == "approved" and c3.button("Push to GitHub", key=f"p{a['id']}"):
                out = call("POST", f"/approvals/{a['id']}/push")
                if out:
                    st.success(f"Pushed, commit {out['commit']}")
    st.divider()
    st.caption("LinkedIn and Rozee.pk have no public write API: suggested updates for them arrive in the final version as copy-ready text.")

else:
    st.header("Usage and audit")
    st.subheader("Latency and cost per task")
    st.dataframe(call("GET", "/usage") or [])
    st.subheader("Audit log")
    st.dataframe(call("GET", "/audit") or [])
    if st.button("Delete all my data"):
        call("DELETE", "/me")
        st.success("Deleted.")
