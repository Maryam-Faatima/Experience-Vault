import { useCallback, useEffect, useState } from 'react'
import usePersistentState from '../hooks/usePersistentState.js'
import { api } from '../api/client.js'
import ErrorNotice from '../components/ErrorNotice.jsx'
import { Empty, Field, Panel } from '../components/ui.jsx'

const PLATFORMS = [['linkedin', 'LinkedIn'], ['rozee', 'Rozee.pk']]

function PlatformText() {
  const [platform, setPlatform] = usePersistentState('publish:platform', 'linkedin')
  const [current, setCurrent] = usePersistentState('publish:current', '')
  const [res, setRes] = usePersistentState('publish:res', null)
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState(null)
  const [copied, setCopied] = useState(false)

  const run = async () => {
    setBusy(true); setError(null); setCopied(false)
    try { setRes(await api.post(`/platforms/${platform}/suggest`, { current_text: current })) } catch (e) { setError(e) } finally { setBusy(false) }
  }
  const copy = async () => {
    try { await navigator.clipboard.writeText(res.text); setCopied(true) } catch { setCopied(false) }
  }

  return (
    <Panel title="LinkedIn and Rozee.pk text">
      <p className="lead">These sites do not let other apps edit your profile. The app writes text from your confirmed entries, shows it next to what you have now, and lists what to change. You paste it yourself.</p>
      <div className="stack">
        <Field label="Platform">
          <div className="row">
            {PLATFORMS.map(([id, name]) => (
              <label key={id} className="row"><input type="radio" name="platform" checked={platform === id} onChange={() => setPlatform(id)} /> {name}</label>
            ))}
          </div>
        </Field>
        <Field label="Your current profile text (optional)" hint="Paste your About or summary section so the app can tell you what is missing.">
          <textarea rows={5} value={current} onChange={(e) => setCurrent(e.target.value)} />
        </Field>
        <button className="btn btn-primary" disabled={busy} onClick={run}>{busy ? 'Writing' : 'Suggest text'}</button>
      </div>
      <ErrorNotice error={error} onRetry={run} />
      {res && (
        <div className="stack">
          <div className="notice">{res.note}</div>
          <div className="grid-2">
            <div>
              <h3>Now</h3>
              <pre className="diff">{res.current_text || '(nothing pasted)'}</pre>
            </div>
            <div>
              <div className="row"><h3 className="grow">Suggested</h3><button className="btn btn-outline" onClick={copy}>{copied ? 'Copied' : 'Copy'}</button></div>
              <pre className="diff">{res.text || '(no supported text could be written)'}</pre>
            </div>
          </div>
          <h3>What to change</h3>
          <ul>{res.checklist.map((c, i) => <li key={i}>{c.detail}</li>)}</ul>
          {res.warnings.length > 0 && (
            <div className="notice notice-warn">
              <strong>Left out because your vault does not support it:</strong>
              <ul>{res.warnings.map((w, i) => <li key={i}>{w.text} ({w.reasons.join('; ')})</li>)}</ul>
            </div>
          )}
        </div>
      )}
    </Panel>
  )
}

function DevTo() {
  const [entries, setEntries] = useState([])
  const [entryId, setEntryId] = usePersistentState('devto:entry', '')
  const [items, setItems] = usePersistentState('devto:items', [])
  const [dropped, setDropped] = usePersistentState('devto:dropped', [])
  const [token, setToken] = useState('')
  const [error, setError] = useState(null)
  const [busy, setBusy] = useState(false)
  const [saved, setSaved] = useState('')

  const load = useCallback(async () => {
    try {
      const [e, a] = await Promise.all([api.get('/entries'), api.get('/approvals')])
      setEntries(e.filter((x) => x.status === 'confirmed' && x.kind !== 'education' && x.kind !== 'certificate' && x.kind !== 'award'))
      setItems(a.filter((r) => r.action === 'publish_devto_draft'))
    } catch (err) { setError(err) }
  }, [])
  useEffect(() => { load() }, [load])
  const act = async (fn, note = '') => {
    setBusy(true); setError(null); setSaved('')
    try { await fn(); setSaved(note); await load() } catch (e) { setError(e) } finally { setBusy(false) }
  }

  return (
    <Panel title="dev.to draft">
      <p className="lead">Turn one confirmed entry into an article. You read the exact text first. Approving creates a private draft on dev.to; the app never publishes it publicly.</p>
      <div className="grid-2">
        <div className="stack">
          <Field label="Entry">
            <select value={entryId} onChange={(e) => setEntryId(e.target.value)}>
              <option value="">Choose an entry</option>
              {entries.map((e) => <option key={e.id} value={e.id}>{e.title}</option>)}
            </select>
          </Field>
          <button className="btn btn-primary" disabled={!entryId || busy}
            onClick={() => act(async () => { const r = await api.post('/devto/propose', { entry_id: Number(entryId) }); setDropped(r.dropped || []) }, 'Draft written. Review it below.')}>
            {busy ? 'Writing' : 'Write article draft'}
          </button>
        </div>
        <div className="stack">
          <Field label="dev.to API key" hint="Create one in dev.to Settings, Extensions. Stored encrypted.">
            <input type="password" value={token} onChange={(e) => setToken(e.target.value)} autoComplete="off" />
          </Field>
          <button className="btn btn-outline" disabled={!token || busy} onClick={() => act(async () => { await api.post('/devto/token', { token }); setToken('') }, 'Key saved.')}>Save key</button>
        </div>
      </div>
      {saved && <div className="notice notice-ok">{saved}</div>}
      <ErrorNotice error={error} onRetry={load} />
      {dropped.length > 0 && (
        <div className="notice notice-warn">
          <strong>Sentences left out because your entry does not support them:</strong>
          <ul>{dropped.map((d, i) => <li key={i}>{d.text}</li>)}</ul>
        </div>
      )}
      {items.length === 0 ? <Empty title="No drafts">Write an article draft above to review it here.</Empty> : items.map((r) => (
        <div key={r.id} className="approval">
          <div className="row">
            <strong className="grow">{r.target}</strong>
            <span className={`tag ${r.status === 'approved' || r.status === 'executed' ? 'tag-mint' : r.status === 'rejected' ? 'tag-orange' : ''}`}>{r.status}</span>
          </div>
          <pre className="diff">{r.diff.split('\n').map((l, i) => <span key={i} className={l.startsWith('+') ? 'add' : ''}>{l}{'\n'}</span>)}</pre>
          <div className="row">
            {r.status === 'pending' && <>
              <button className="btn btn-primary" disabled={busy} onClick={() => act(() => api.post(`/approvals/${r.id}/decide`, { approve: true }), 'Approved. You can create the draft now.')}>Approve</button>
              <button className="btn btn-ghost" disabled={busy} onClick={() => act(() => api.post(`/approvals/${r.id}/decide`, { approve: false }), 'Rejected.')}>Reject</button>
            </>}
            {r.status === 'approved' && <button className="btn btn-primary" disabled={busy} onClick={() => act(() => api.post(`/approvals/${r.id}/push`), 'Draft created on dev.to (not published).')}>Create draft on dev.to</button>}
          </div>
        </div>
      ))}
    </Panel>
  )
}

export default function Publish() {
  return (
    <div className="page">
      <h1 className="page-title">Other platforms</h1>
      <p className="lead">Everything here comes from your confirmed entries, and every sentence is checked against them.</p>
      <PlatformText />
      <DevTo />
    </div>
  )
}
