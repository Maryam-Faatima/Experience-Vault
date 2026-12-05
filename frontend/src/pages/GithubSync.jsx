import { useCallback, useEffect, useState } from 'react'
import usePersistentState from '../hooks/usePersistentState.js'
import { api } from '../api/client.js'
import ErrorNotice from '../components/ErrorNotice.jsx'
import { Empty, Field, Panel } from '../components/ui.jsx'

export default function GithubSync() {
  const [owner, setOwner] = usePersistentState('github:owner', '')
  const [repo, setRepo] = usePersistentState('github:repo', '')
  const [token, setToken] = useState('')
  const [items, setItems] = usePersistentState('github:items', [])
  const [error, setError] = useState(null)
  const [busy, setBusy] = useState(false)
  const [saved, setSaved] = useState('')

  const load = useCallback(() => api.get('/approvals').then((a) => setItems(a.filter((r) => r.action === 'push_readme'))).catch(setError), [])
  useEffect(() => { load() }, [load])
  const act = async (fn, note = '') => {
    setBusy(true)
    setError(null)
    setSaved('')
    try { await fn(); setSaved(note); await load() } catch (e) { setError(e) } finally { setBusy(false) }
  }

  return (
    <div className="page">
      <h1 className="page-title">GitHub profile</h1>
      <p className="lead">Draft an update to your profile README from your vault. Nothing is published until you approve the exact change.</p>
      <div className="grid-2">
        <Panel title="Draft an update">
          <div className="stack">
            <Field label="GitHub username"><input value={owner} onChange={(e) => setOwner(e.target.value)} /></Field>
            <Field label="Repository" hint={`Leave empty to use your profile repository (${owner.trim() || 'username'}/${owner.trim() || 'username'}), the one whose README shows on your GitHub profile.`}>
              <input value={repo} onChange={(e) => setRepo(e.target.value)} placeholder={owner.trim() || 'username'} />
            </Field>
            <button className="btn btn-primary" disabled={!owner.trim() || busy} onClick={() => act(() => api.post('/sync/readme/propose', { owner, repo: repo.trim() || null }), 'Draft created.')}>Draft README change</button>
          </div>
        </Panel>
        <Panel title="Access token">
          <div className="stack">
            <Field label="Fine-grained token" hint="Only for your profile repository, with Contents: write. Stored encrypted.">
              <input type="password" value={token} onChange={(e) => setToken(e.target.value)} autoComplete="off" />
            </Field>
            <button className="btn btn-outline" disabled={!token || busy} onClick={() => act(async () => { await api.post('/github/token', { token }); setToken('') }, 'Token saved.')}>Save token</button>
          </div>
        </Panel>
      </div>
      {saved && <div className="notice notice-ok">{saved}</div>}
      <ErrorNotice error={error} onRetry={load} />
      <Panel title="Changes waiting for you">
        {items.length === 0 ? <Empty title="No drafts">Draft a README change above to review it here.</Empty> : items.map((r) => (
          <div key={r.id} className="approval">
            <div className="row">
              <strong className="grow">{r.target}</strong>
              <span className={`tag ${r.status === 'approved' ? 'tag-mint' : r.status === 'rejected' ? 'tag-orange' : ''}`}>{r.status}</span>
            </div>
            <pre className="diff">{r.diff.split('\n').map((l, i) => <span key={i} className={l.startsWith('+') ? 'add' : l.startsWith('-') ? 'del' : ''}>{l}{'\n'}</span>)}</pre>
            <div className="row">
              {r.status === 'pending' && <>
                <button className="btn btn-primary" disabled={busy} onClick={() => act(() => api.post(`/approvals/${r.id}/decide`, { approve: true }), 'Approved. You can publish it now.')}>Approve</button>
                <button className="btn btn-ghost" disabled={busy} onClick={() => act(() => api.post(`/approvals/${r.id}/decide`, { approve: false }), 'Rejected.')}>Reject</button>
              </>}
              {r.status === 'approved' && <button className="btn btn-primary" disabled={busy} onClick={() => act(() => api.post(`/approvals/${r.id}/push`), 'Published to GitHub.')}>Publish to GitHub</button>}
            </div>
          </div>
        ))}
      </Panel>
    </div>
  )
}
