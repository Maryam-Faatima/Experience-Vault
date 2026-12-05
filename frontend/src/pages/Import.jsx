import { useEffect, useState } from 'react'
import usePersistentState from '../hooks/usePersistentState.js'
import { Link } from 'react-router-dom'
import { api, ApiError } from '../api/client.js'
import ErrorNotice from '../components/ErrorNotice.jsx'
import { Field, Panel, Spinner } from '../components/ui.jsx'

// An import keeps running when the user opens another page, so the job lives outside the component:
// the spinner, the error and the result are all still there when the user comes back.
const RES_KEY = 'ev:draft:import:res'   // same prefix as the other drafts, so logout clears it
const readRes = () => { try { const r = sessionStorage.getItem(RES_KEY); return r ? JSON.parse(r) : null } catch { return null } }
const writeRes = (v) => {
  try {
    if (v == null) sessionStorage.removeItem(RES_KEY); else sessionStorage.setItem(RES_KEY, JSON.stringify(v))
    return true
  } catch { return false }
}
const job = { busy: '', error: null, res: null, last: null, listeners: new Set() }
const publish = (patch) => { Object.assign(job, patch); job.listeners.forEach((f) => f()) }
function startJob(label, fn) {
  writeRes(null)
  publish({ busy: label, error: null, res: null, last: () => startJob(label, fn) })
  return fn()
    .then((r) => { publish({ res: writeRes(r) ? null : r }) })
    .catch((e) => publish({ error: e }))
    .finally(() => publish({ busy: '' }))
}

const asError = (d) => (d ? new ApiError({ kind: 'http', ...d, retryAfter: d.retry_after }) : null)

function Result({ res }) {
  if (!res) return null
  const rows = res.entries || []
  return (
    <Panel title="What was found">
      {res.note && <div className="notice">{res.note}</div>}
      {res.error_detail && <ErrorNotice error={asError(res.error_detail)} compact />}
      {res.errors?.map((e) => <ErrorNotice key={e.repo} error={asError({ ...e, message: `${e.repo}: ${e.message}` })} compact />)}
      {res.repos !== undefined && (
        <p className="muted small">
          {res.repos} repositories read. {res.skipped_unchanged?.length || 0} unchanged since last import were skipped.
          {' '}{res.model_calls_saved || 0} model calls were not needed.
        </p>
      )}
      {rows.length > 0 && (
        <table className="table">
          <thead><tr><th>Entry</th><th>Result</th><th>To check</th></tr></thead>
          <tbody>
            {rows.map((r) => (
              <tr key={r.entry_id}>
                <td>{r.title || `Entry ${r.entry_id}`}</td>
                <td><span className={`tag ${r.status === 'conflict' ? 'tag-orange' : r.status === 'new' ? 'tag-mint' : ''}`}>{r.status}</span></td>
                <td className="muted">{[...(r.missing || []), ...(r.conflicts || []).map((c) => `${c} conflicts`)].join(', ') || 'nothing'}</td>
              </tr>
            ))}
          </tbody>
        </table>
      )}
      {rows.length > 0 && <Link className="btn btn-primary" to="/vault">Review in the vault</Link>}
    </Panel>
  )
}

export default function Import() {
  const [file, setFile] = useState(null)
  const [kind, setKind] = usePersistentState('import:kind', 'cv')
  const [text, setText] = usePersistentState('import:text', '')
  const [gh, setGh] = usePersistentState('import:gh', '')
  const [limit, setLimit] = usePersistentState('import:limit', 8)
  const [, tick] = useState(0)
  useEffect(() => {
    const f = () => tick((n) => n + 1)
    job.listeners.add(f)
    f()
    return () => { job.listeners.delete(f) }
  }, [])
  const { busy, error, last } = job
  const res = busy ? null : (readRes() ?? job.res)
  const run = (label, fn) => { startJob(label, fn) }
  const sendFile = (e) => {
    e.preventDefault()
    const f = new FormData()
    f.append('file', file)
    f.append('kind', kind)
    run('Reading the file', () => api.upload('/import/file', f, { timeout: 180000 }))
  }

  return (
    <div className="page">
      <h1 className="page-title">Import your evidence</h1>
      <p className="lead">Nothing you import is used until you confirm it in the vault. Re-importing the same file costs no model calls.</p>
      <div className="grid-3">
        <Panel title="Upload a file">
          <form onSubmit={sendFile} className="stack">
            <Field label="CV, certificate or README" hint="PDF, DOCX, TXT or MD, up to 10 MB.">
              <input type="file" accept=".pdf,.docx,.txt,.md" onChange={(e) => setFile(e.target.files[0] || null)} />
            </Field>
            <Field label="Type">
              <select value={kind} onChange={(e) => setKind(e.target.value)}>
                <option value="cv">CV</option><option value="certificate">Certificate</option>
                <option value="repo">README</option><option value="text">Other</option>
              </select>
            </Field>
            <button className="btn btn-primary" disabled={!file || busy}>Extract entries</button>
          </form>
        </Panel>
        <Panel title="Paste text">
          <div className="stack">
            <textarea rows={7} value={text} onChange={(e) => setText(e.target.value)} placeholder="Paste a project description, job or course" />
            <button className="btn btn-primary" disabled={text.trim().length < 20 || busy}
              onClick={() => run('Reading the text', () => api.post('/import/text', { text, kind: 'text' }, { timeout: 180000 }))}>
              Extract entries
            </button>
          </div>
        </Panel>
        <Panel title="GitHub repositories">
          <div className="stack">
            <Field label="Username"><input value={gh} onChange={(e) => setGh(e.target.value)} placeholder="octocat" /></Field>
            <Field label="Most recent repositories" hint="Each repository with a README uses one model call.">
              <input type="number" min={1} max={30} value={limit} onChange={(e) => setLimit(Number(e.target.value))} />
            </Field>
            <button className="btn btn-primary" disabled={!gh.trim() || busy}
              onClick={() => run('Reading repositories', () => api.post('/import/github', { username: gh, limit }, { timeout: 300000 }))}>
              Import repositories
            </button>
          </div>
        </Panel>
      </div>
      {busy && <Spinner label={busy} />}
      <ErrorNotice error={error} onRetry={last} />
      <Result res={res} />
    </div>
  )
}
