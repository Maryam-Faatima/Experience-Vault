import { useCallback, useState } from 'react'

export function Panel({ title, action, children, className = '' }) {
  return (
    <section className={`panel ${className}`}>
      {(title || action) && (
        <header className="panel-head">
          {title && <h2>{title}</h2>}
          {action}
        </header>
      )}
      {children}
    </section>
  )
}

export function Cube3D() {
  return (
    <div className="cube-wrap" aria-hidden>
      <div className="cube"><i /><i /><i /><i /><i /><i /></div>
    </div>
  )
}

export function Stat({ label, value, sub, tone }) {
  return (
    <div className={`stat ${tone ? `stat-${tone}` : ''}`}>
      <span className="stat-label">{label}</span>
      <span className="stat-value">{value}</span>
      {sub && <span className="stat-sub">{sub}</span>}
    </div>
  )
}

export function Field({ label, children, hint }) {
  return (
    <label className="field">
      <span>{label}</span>
      {children}
      {hint && <small className="muted">{hint}</small>}
    </label>
  )
}

export function Empty({ title, children }) {
  return (
    <div className="empty">
      <strong>{title}</strong>
      {children && <p>{children}</p>}
    </div>
  )
}

export function Spinner({ label = 'Working' }) {
  return <span className="spinner" role="status"><span className="spinner-dot" />{label}</span>
}

export const KIND_COLOR = {
  project: 'var(--mint)', work: 'var(--violet)', education: 'var(--sky)', certificate: 'var(--orange)', other: 'var(--muted)',
}

export function KindDot({ kind }) {
  return <span className="kind-dot" style={{ background: KIND_COLOR[kind] || KIND_COLOR.other }} aria-hidden />
}

// Run an async call with loading and error state. Returns [run, busy, error, setError].
export function useAction(fn) {
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState(null)
  const run = useCallback(async (...args) => {
    setBusy(true)
    setError(null)
    try {
      return await fn(...args)
    } catch (e) {
      setError(e)
      return undefined
    } finally {
      setBusy(false)
    }
  }, [fn])
  return [run, busy, error, setError]
}
