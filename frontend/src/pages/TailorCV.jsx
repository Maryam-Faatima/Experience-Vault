import { useEffect, useState } from 'react'
import usePersistentState from '../hooks/usePersistentState.js'
import { Link } from 'react-router-dom'
import { api, download } from '../api/client.js'
import ErrorNotice from '../components/ErrorNotice.jsx'
import { Empty, Field, Panel, Spinner } from '../components/ui.jsx'

// CV generation keeps running when the user opens another page, so the job lives outside the component.
// A finished CV is written to the same session draft the page reads, so it is there when the user comes back.
const CV_KEY = 'ev:draft:tailor:cv'
const gen = { busy: false, error: null, done: null, listeners: new Set() }
const publish = (patch) => { Object.assign(gen, patch); gen.listeners.forEach((f) => f()) }
function startGenerate(body) {
  publish({ busy: true, error: null, done: null })
  return api.post('/cv/generate', body, { timeout: 300000 })
    .then((res) => {
      try { sessionStorage.setItem(CV_KEY, JSON.stringify(res)) } catch { /* the page still shows it if it is mounted */ }
      publish({ done: res })
    })
    .catch((e) => publish({ error: e }))
    .finally(() => publish({ busy: false }))
}

export default function TailorCV() {
  const [jd, setJd] = usePersistentState('tailor:jd', '')
  const [name, setName] = usePersistentState('tailor:name', '')
  const [profile, setProfile] = useState(null)
  const [cv, setCv] = usePersistentState('tailor:cv', null)
  const [versions, setVersions] = useState([])
  const [, tick] = useState(0)
  const [error, setError] = useState(null)
  const busy = gen.busy

  const loadVersions = () => api.get('/cv/versions').then(setVersions).catch(() => {})
  useEffect(() => { loadVersions(); api.get('/profile').then(setProfile).catch(() => {}) }, [])
  useEffect(() => {
    const f = () => {
      tick((n) => n + 1)
      if (gen.done) { setCv(gen.done); gen.done = null; loadVersions() }
      if (gen.error) { setError(gen.error); gen.error = null }
    }
    gen.listeners.add(f)
    f()
    return () => { gen.listeners.delete(f) }
  }, [])

  const generate = () => {
    setError(null)
    startGenerate({ job_description: jd, name: name || profile?.full_name || 'Your Name' })
  }
  const open = async (id) => {
    setError(null)
    try { const v = await api.get(`/cv/${id}`); setCv({ ...v.content, version_id: v.id }) } catch (e) { setError(e) }
  }
  const exportAs = async (fmt) => {
    setError(null)
    try { await download(`/cv/${cv.version_id}/export?fmt=${fmt}&name=${encodeURIComponent(name)}`, `cv-${cv.version_id}.${fmt}`) }
    catch (e) { setError(e) }
  }

  return (
    <div className="page">
      <h1 className="page-title">Create a CV</h1>
      <p className="lead">The CV uses only confirmed vault entries. Each line is checked against its source, and lines that cannot be backed up are removed.</p>
      <div className="grid-side">
        <Panel title="Job advert">
          <div className="stack">
            <Field label="Name on the CV" hint="Leave empty to use the name in My details."><input value={name} onChange={(e) => setName(e.target.value)} placeholder={profile?.full_name || 'Your Name'} /></Field>
            <textarea rows={12} value={jd} onChange={(e) => setJd(e.target.value)} placeholder="Paste the full job advert, including requirements" />
            <button className="btn btn-primary" disabled={busy || jd.trim().length < 10} onClick={generate}>
              {busy ? 'Writing and checking' : 'Generate CV'}
            </button>
            {busy && <Spinner label="This takes 3 to 5 model calls" />}
          </div>
          {versions.length > 0 && (
            <>
              <h3 className="sub">Earlier versions</h3>
              <ul className="list">
                {versions.slice(0, 8).map((v) => (
                  <li key={v.id}><button className="linklike grow ellipsis" onClick={() => open(v.id)}>{v.target || `Version ${v.id}`}</button>
                    <span className="muted small">{v.created_at.slice(0, 10)}</span></li>
                ))}
              </ul>
            </>
          )}
        </Panel>
        <div className="stack">
          <ErrorNotice error={error} onRetry={generate} />
          {!cv ? (
            <Panel><Empty title="No CV yet">Paste a job advert on the left and press Generate. Contact details come from <Link to="/profile">My details</Link>.</Empty></Panel>
          ) : (
            <Panel title="Your tailored CV" action={
              <div className="row">
                <button className="btn btn-outline" onClick={() => exportAs('docx')}>Download Word</button>
                <button className="btn btn-primary" onClick={() => exportAs('pdf')}>Download PDF</button>
              </div>}>
              {profile && (profile.email || profile.phone || profile.city) && (
                <p className="cv-contact">{[profile.email, profile.phone, profile.city, profile.linkedin, profile.github, profile.website].filter(Boolean).join('  |  ')}</p>
              )}
              {cv.summary && <p className="cv-summary">{cv.summary}</p>}
              {cv.skills?.length > 0 && <div className="cv-block"><h3>Skills</h3><p>{cv.skills.join(', ')}</p></div>}
              {cv.sections?.map((s) => (
                <article key={s.entry_id} className="cv-section">
                  <h3>{s.title}</h3>
                  <p className="muted small">{[s.role, s.organisation].filter(Boolean).join(', ')} {s.start || ''}{s.end ? ` to ${s.end}` : ''}</p>
                  <ul>{s.bullets.map((b, i) => <li key={i}>{b}</li>)}</ul>
                </article>
              ))}
              {cv.education?.length > 0 && (
                <div className="cv-block"><h3>Education</h3>
                  {cv.education.map((e) => (
                    <p key={e.entry_id}><strong>{e.title}</strong>{[e.role, e.organisation].filter(Boolean).length > 0 && `, ${[e.role, e.organisation].filter(Boolean).join(', ')}`}
                      {e.start ? ` (${e.start}${e.end ? ` to ${e.end}` : ''})` : ''}</p>
                  ))}
                </div>
              )}
              {cv.certificates?.length > 0 && (
                <div className="cv-block"><h3>Certificates</h3>
                  {cv.certificates.map((e) => (
                    <p key={e.entry_id}><strong>{e.title}</strong>{e.organisation ? `, ${e.organisation}` : ''}{e.start ? ` (${e.start})` : ''}</p>
                  ))}
                </div>
              )}
              {cv.awards?.length > 0 && (
                <div className="cv-block"><h3>Honors and Awards</h3>
                  {cv.awards.map((e) => (
                    <p key={e.entry_id}><strong>{e.title}</strong>{e.organisation ? `, ${e.organisation}` : ''}{e.start ? ` (${e.start})` : ''}</p>
                  ))}
                </div>
              )}
              {(cv.extra_sections || []).map((sec) => (
                <div className="cv-block" key={sec.heading}><h3>{sec.heading}</h3>
                  {sec.items.map((e) => (
                    <p key={e.entry_id}>{e.title.trim().toLowerCase() !== sec.heading.trim().toLowerCase() && <strong>{e.title} </strong>}{e.description}</p>
                  ))}
                </div>
              ))}
              {cv.gaps?.length > 0 && <div className="notice notice-warn"><strong>The job asks for skills your vault does not show: </strong>{cv.gaps.join(', ')}</div>}
              {cv.warnings?.length > 0 && (
                <div className="notice notice-warn">
                  <strong>{cv.warnings.length} lines were removed because the evidence did not support them</strong>
                  <ul>{cv.warnings.map((w, i) => <li key={i}>{w.text} <span className="muted">({w.label})</span></li>)}</ul>
                </div>
              )}
            </Panel>
          )}
        </div>
      </div>
    </div>
  )
}
