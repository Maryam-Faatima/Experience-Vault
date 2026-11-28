import { useState } from 'react'
import { Link, Navigate, useNavigate } from 'react-router-dom'
import { useAuth } from '../context/AuthContext.jsx'
import ErrorNotice from '../components/ErrorNotice.jsx'
import { Brand } from '../components/Layout.jsx'
import { Cube3D, Field, PasswordInput } from '../components/ui.jsx'

export function AuthFrame({ title, lead, children }) {
  return (
    <div className="auth">
      <Cube3D />
      <div className="auth-card">
        <Brand />
        <h1>{title}</h1>
        <p className="auth-lead">{lead}</p>
        {children}
      </div>
    </div>
  )
}

export default function Login() {
  const { user, login, sessionNote } = useAuth()
  const nav = useNavigate()
  const [email, setEmail] = useState('')
  const [password, setPassword] = useState('')
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState(null)
  if (user) return <Navigate to="/" replace />

  const submit = async (e) => {
    e.preventDefault()
    setBusy(true)
    setError(null)
    try {
      await login(email, password)
      nav('/')
    } catch (err) {
      setError(err)
    } finally {
      setBusy(false)
    }
  }
  return (
    <AuthFrame title="Log in" lead="Your verified experience, ready to turn into a CV for any job.">
      <form onSubmit={submit} className="stack">
        {sessionNote && <div className="notice">{sessionNote}. Log in again to continue.</div>}
        <Field label="Email"><input type="email" autoComplete="email" required value={email} onChange={(e) => setEmail(e.target.value)} /></Field>
        <Field label="Password"><PasswordInput autoComplete="current-password" required value={password} onChange={(e) => setPassword(e.target.value)} /></Field>
        <ErrorNotice error={error} compact />
        <button className="btn btn-primary btn-wide" disabled={busy}>{busy ? 'Logging in' : 'Log in'}</button>
        <p className="muted small">No account yet? <Link to="/signup">Create one</Link></p>
      </form>
    </AuthFrame>
  )
}
