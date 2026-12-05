import { useCallback, useEffect, useState } from 'react'
import { Link } from 'react-router-dom'
import { api } from '../api/client.js'
import ErrorNotice from '../components/ErrorNotice.jsx'
import { EvidenceTrail } from '../components/charts.jsx'
import { Empty, KindDot, Panel, Spinner, Stat } from '../components/ui.jsx'

export default function VaultSummary() {
  const [data, setData] = useState(null)
  const [error, setError] = useState(null)

  const load = useCallback(async () => {
    setError(null)
    try {
      const [entries, conflicts, versions, usage, audit] = await Promise.all([
        api.get('/entries'), api.get('/conflicts'), api.get('/cv/versions'), api.get('/usage'), api.get('/audit?limit=8'),
      ])
      setData({ entries, conflicts, versions, usage, audit })
    } catch (e) {
      setError(e)
    }
  }, [])
  useEffect(() => { load() }, [load])

  if (error) return <ErrorNotice error={error} onRetry={load} />
  if (!data) return <Spinner label="Loading your vault" />
  const confirmed = data.entries.filter((e) => e.status === 'confirmed')
  const pending = data.entries.filter((e) => e.status === 'pending')
  const { today } = data.usage
  const hits = data.usage.by_task.reduce((s, t) => s + t.cache_hits, 0)

  return (
    <div className="page">
      <h1 className="page-title">Your vault</h1>
      <p className="lead">A summary of everything you have imported, confirmed and created.</p>
      <div className="stats">
        <Stat label="Confirmed entries" value={confirmed.length} sub="used for CVs" tone="mint" />
        <Stat label="Waiting for review" value={pending.length + data.conflicts.length} sub={`${data.conflicts.length} conflicts`} tone={pending.length ? 'orange' : ''} />
        <Stat label="CVs created" value={data.versions.length} sub="all versions kept" />
        <Stat label="Model calls today" value={`${today.live_calls}${today.limit ? ` / ${today.limit}` : ''}`} sub={`${hits} answered from cache`} />
      </div>
      <div className="grid-2">
        <Panel title="Needs your review" action={<Link className="btn btn-ghost" to="/vault">Open review</Link>}>
          {pending.length === 0 ? (
            <Empty title="Nothing to review">New imports appear here before they can be used in a CV.</Empty>
          ) : (
            <ul className="list">
              {pending.slice(0, 7).map((e) => (
                <li key={e.id}><KindDot kind={e.kind} /><span className="grow">{e.title}</span>
                  {e.missing?.length > 0 && <span className="tag tag-orange">{e.missing.length} missing</span>}</li>
              ))}
            </ul>
          )}
        </Panel>
        <Panel title="Your experience over time">
          <EvidenceTrail entries={confirmed} />
          <div className="legend">
            {['work', 'project', 'education', 'certificate', 'award'].map((k) => <span key={k}><KindDot kind={k} />{k}</span>)}
          </div>
        </Panel>
      </div>
      <div className="grid-2">
        <Panel title="Recent CVs" action={<Link className="btn btn-ghost" to="/tailor">New CV</Link>}>
          {data.versions.length === 0 ? <Empty title="No CVs yet">Paste a job advert on the Create a CV page to make your first one.</Empty> : (
            <ul className="list">
              {data.versions.slice(0, 5).map((v) => (
                <li key={v.id}><span className={`tag ${v.state === 'AUDITED' ? 'tag-mint' : ''}`}>{v.state.toLowerCase()}</span>
                  <span className="grow ellipsis">{v.target || 'Untitled job'}</span>
                  <span className="muted small">{v.created_at.slice(0, 10)}</span></li>
              ))}
            </ul>
          )}
        </Panel>
        <Panel title="Recent activity">
          <ul className="list">
            {data.audit.map((a) => (
              <li key={a.id}><span className="tag">{a.actor}</span><span className="grow">{a.action.replaceAll('_', ' ')}</span>
                <span className="muted small">{a.at.slice(5, 16).replace('T', ' ')}</span></li>
            ))}
          </ul>
        </Panel>
      </div>
    </div>
  )
}
