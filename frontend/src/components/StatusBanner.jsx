import { useCallback, useEffect, useState } from 'react'
import { api } from '../api/client.js'
import ErrorNotice from './ErrorNotice.jsx'

// Watches the API and the model providers, and says plainly which one is down and why.
export default function StatusBanner() {
  const [apiError, setApiError] = useState(null)
  const [providers, setProviders] = useState(null)
  const [hidden, setHidden] = useState(false)

  const check = useCallback(async (refresh = false) => {
    try {
      await api.get('/health', { timeout: 90000, auth: false })
      setApiError(null)
      const p = await api.get(`/health/providers${refresh ? '?refresh=true' : ''}`, { timeout: 90000, auth: false })
      setProviders(p)
    } catch (e) {
      setApiError(e)
    }
  }, [])

  useEffect(() => {
    check()
    const t = setInterval(() => check(), 30000)
    const back = () => check()
    window.addEventListener('online', back)
    return () => { clearInterval(t); window.removeEventListener('online', back) }
  }, [check])

  if (apiError) return <div className="banner"><ErrorNotice error={apiError} onRetry={() => check(true)} compact /></div>
  const bad = providers?.providers?.filter((p) => !p.ok) || []
  if (!bad.length || hidden) return null
  const allDown = !providers.any_ok
  return (
    <div className={`banner banner-${allDown ? 'error' : 'warn'}`} role="status">
      <div className="banner-text">
        <strong>{allDown ? 'No AI model is working. Imports, CVs and the assistant will fail.' : 'Backup AI model only.'}</strong>
        {bad.map((p) => (
          <span key={p.provider}>
            <span className="tag">{p.role}: {p.provider}</span> {p.message}. {p.hint}
          </span>
        ))}
      </div>
      <div className="banner-actions">
        <button className="btn btn-ghost" onClick={() => check(true)}>Check again</button>
        {!allDown && <button className="btn btn-ghost" onClick={() => setHidden(true)}>Hide</button>}
      </div>
    </div>
  )
}
