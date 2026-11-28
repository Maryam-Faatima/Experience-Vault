import { useState } from 'react'
import { Link, Navigate, useNavigate } from 'react-router-dom'
import { useAuth } from '../context/AuthContext.jsx'
import ErrorNotice from '../components/ErrorNotice.jsx'
import { Field, PasswordInput } from '../components/ui.jsx'
import { AuthFrame } from './Login.jsx'

export default function Signup() {
  const { user, signup } = useAuth()
  const nav = useNavigate()
  const [form, setForm] = useState({ name: '', email: '', password: '', confirm: '' })
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState(null)
  if (user) return <Navigate to="/" replace />
  const set = (k) => (e) => setForm({ ...form, [k]: e.target.value })
  const mismatch = form.confirm && form.confirm !== form.password

  const submit = async (e) => {
    e.preventDefault()
    if (mismatch) return
    setBusy(true)
    setError(null)
    try {
      await signup(form.name, form.email, form.password)
      nav('/import')
    } catch (err) {
      setError(err)
    } finally {
      setBusy(false)
    }
  }
  return (
    <AuthFrame title="Create your vault" lead="Import a CV and your GitHub once. Generate tailored, checkable CVs after that.">
      <form onSubmit={submit} className="stack">
        <Field label="Name"><input autoComplete="name" value={form.name} onChange={set('name')} /></Field>
        <Field label="Email"><input type="email" autoComplete="email" required value={form.email} onChange={set('email')} /></Field>
        <Field label="Password" hint="At least 8 characters.">
          <PasswordInput autoComplete="new-password" minLength={8} required value={form.password} onChange={set('password')} />
        </Field>
        <Field label="Confirm password" hint={mismatch ? 'The passwords do not match.' : ''}>
          <PasswordInput label="confirmation" autoComplete="new-password" required value={form.confirm} onChange={set('confirm')} aria-invalid={mismatch} />
        </Field>
        <ErrorNotice error={error} compact />
        <button className="btn btn-primary btn-wide" disabled={busy || mismatch}>{busy ? 'Creating account' : 'Create account'}</button>
        <p className="muted small">Already registered? <Link to="/login">Log in</Link></p>
      </form>
    </AuthFrame>
  )
}
