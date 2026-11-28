import { useCallback, useEffect, useState } from 'react'
import { api } from '../api/client.js'
import ErrorNotice from '../components/ErrorNotice.jsx'
import { UsageBars } from '../components/charts.jsx'
import { Panel, Spinner, Stat } from '../components/ui.jsx'
import { useAuth } from '../context/AuthContext.jsx'

export default function Usage() {
  const { logout } = useAuth()
  const [usage, setUsage] = useState(null)
  const [audit, setAudit] = useState([])
  const [error, setError] = useState(null)

  const load = useCallback(async () => {
    setError(null)
    try {
      const [u, a] = await Promise.all([api.get('/usage'), api.get('/audit?limit=60')])
      setUsage(u)
      setAudit(a)
    } catch (e) { setError(e) }
  }, [])
  useEffect(() => { load() }, [load])

  const wipe = async () => {
    if (!window.confirm('Delete every entry, source, CV and token in your vault? This cannot be undone.')) return
    try { await api.del('/me'); await api.del('/auth/account'); logout('Your account and data were deleted') } catch (e) { setError(e) }
  }
  if (error) return <ErrorNotice error={error} onRetry={load} />
  if (!usage) return <Spinner label="Loading usage" />
  const calls = usage.by_task.reduce((s, t) => s + t.calls, 0)
  const hits = usage.by_task.reduce((s, t) => s + t.cache_hits, 0)
  const cost = usage.by_task.reduce((s, t) => s + t.cost_usd, 0)
  const pct = usage.today.limit ? Math.min(100, Math.round((usage.today.live_calls / usage.today.limit) * 100)) : 0

  return (
    <div className="page">
      <h1 className="page-title">Usage and activity</h1>
      <div className="stats">
        <Stat label="Live model calls today" value={usage.today.live_calls} sub={usage.today.limit ? `limit ${usage.today.limit}` : 'no daily limit'} tone={pct > 80 ? 'orange' : ''} />
        <Stat label="Answered from cache" value={calls ? `${Math.round((hits / calls) * 100)}%` : '0%'} sub={`${hits} of ${calls} requests`} tone="mint" />
        <Stat label="Estimated cost" value={`$${cost.toFixed(4)}`} sub="all time" />
        <Stat label="Saved answers" value={usage.cache_entries} sub="reused across imports" />
      </div>
      {usage.today.limit > 0 && <div className="meter" aria-label={`${pct}% of today's limit used`}><span style={{ width: `${pct}%` }} /></div>}
      <div className="grid-2">
        <Panel title="Last 7 days">
          <UsageBars daily={usage.daily} />
          <div className="legend"><span><i className="sw" style={{ background: 'var(--orange)' }} />live call</span><span><i className="sw" style={{ background: 'var(--mint)' }} />from cache</span></div>
        </Panel>
        <Panel title="By task">
          <table className="table">
            <thead><tr><th>Task</th><th>Calls</th><th>Cache</th><th>Failed</th><th>Avg s</th></tr></thead>
            <tbody>{usage.by_task.map((t) => <tr key={t.task}><td>{t.task}</td><td>{t.calls}</td><td>{t.cache_hits}</td><td className={t.failures ? 'orange' : ''}>{t.failures}</td><td>{t.avg_latency_s}</td></tr>)}</tbody>
          </table>
        </Panel>
      </div>
      <Panel title="Activity log">
        <ul className="list">
          {audit.map((a) => <li key={a.id}><span className="tag">{a.actor}</span><span className="grow">{a.action.replaceAll('_', ' ')}</span><span className="muted small">{a.at.slice(0, 16).replace('T', ' ')}</span></li>)}
        </ul>
      </Panel>
      <Panel title="Your data">
        <div className="row"><p className="grow muted">Deletes your account, every entry, source, CV version and stored token.</p>
          <button className="btn btn-danger" onClick={wipe}>Delete account and data</button></div>
      </Panel>
    </div>
  )
}
