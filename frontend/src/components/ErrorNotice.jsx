import { useEffect, useState } from 'react'

const TITLES = {
  offline: 'You are offline',
  unreachable: 'Cannot reach the API server',
  cors: 'The API blocked this page',
  mixed_content: 'Insecure API address',
  timeout: 'The API took too long',
}
const CODE_TITLES = {
  llm_unavailable: 'The AI model failed',
  llm_rate_limited: 'AI model limit reached',
  llm_not_configured: 'No AI model is set up',
  llm_unreachable: 'Cannot reach the AI model',
  daily_budget_exceeded: 'Daily AI limit reached',
  github_rate_limited: 'GitHub limit reached',
  github_user_not_found: 'GitHub user not found',
  github_repo_not_found: 'GitHub repository not found',
  github_token_missing: 'GitHub token needed',
  github_auth_failed: 'GitHub rejected the token',
  github_forbidden: 'GitHub token lacks permission',
  github_conflict: 'README changed on GitHub',
  internal_error: 'The API crashed',
  session_expired: 'Session expired',
  database_busy: 'Database busy',
  database_unavailable: 'Database unavailable',
}

function sideOf(err) {
  if (['offline', 'unreachable', 'cors', 'mixed_content', 'timeout'].includes(err.kind)) return 'Connection'
  const code = String(err.code || '')
  if (code.startsWith('llm_') || code.startsWith('provider_')) return `AI provider: ${err.source}`
  if (err.source && err.source !== 'api') return err.source
  return 'API'
}

export default function ErrorNotice({ error, onRetry, compact = false }) {
  const [left, setLeft] = useState(error?.retryAfter || 0)
  useEffect(() => {
    setLeft(error?.retryAfter || 0)
    if (!error?.retryAfter) return undefined
    const t = setInterval(() => setLeft((s) => (s > 0 ? s - 1 : 0)), 1000)
    return () => clearInterval(t)
  }, [error])
  if (!error) return null
  const title = CODE_TITLES[error.code] || TITLES[error.kind] || 'Something went wrong'
  const attempts = error.details?.attempts || []
  return (
    <div className={`notice notice-error ${compact ? 'notice-compact' : ''}`} role="alert">
      <div className="notice-head">
        <strong>{title}</strong>
        <span className="tag">{sideOf(error)}</span>
      </div>
      <p className="notice-msg">{attempts.length ? 'No model provider could answer this request.' : error.message}</p>
      {attempts.length > 0 && (
        <ul className="attempts">
          {attempts.map((a, i) => (
            <li key={i}>
              <span className="tag">{a.provider}</span>
              <span>{a.message}</span>
            </li>
          ))}
        </ul>
      )}
      {error.hint && <p className="notice-hint">{error.hint}</p>}
      <div className="notice-foot">
        {onRetry && (
          <button className="btn btn-ghost" onClick={onRetry} disabled={left > 0}>
            {left > 0 ? `Try again in ${left}s` : 'Try again'}
          </button>
        )}
        {error.code && <code className="muted small">{error.code}{error.status ? `, HTTP ${error.status}` : ''}</code>}
      </div>
    </div>
  )
}
