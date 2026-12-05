import { useEffect, useState } from 'react'
import usePersistentState from '../hooks/usePersistentState.js'
import { api } from '../api/client.js'
import ErrorNotice from '../components/ErrorNotice.jsx'
import { Field, Panel, Spinner } from '../components/ui.jsx'

const FIELDS = [
  ['full_name', 'Full name', 'Jane Doe', 'Printed as the title of your CV.'],
  ['email', 'Email', 'jane@example.com', ''],
  ['phone', 'Phone', '+92 300 0000000', ''],
  ['city', 'City and country', 'Islamabad, Pakistan', ''],
  ['linkedin', 'LinkedIn', 'linkedin.com/in/yourname', ''],
  ['github', 'GitHub', 'github.com/yourname', ''],
  ['website', 'Website or portfolio', 'yourname.dev', ''],
]

export default function Profile() {
  const [form, setForm] = usePersistentState('profile:form', null)
  const [busy, setBusy] = useState(false)
  const [saved, setSaved] = useState(false)
  const [error, setError] = useState(null)

  const load = () => {
    setError(null)
    api.get('/profile').then((p) => setForm((cur) => cur || p)).catch(setError)
  }
  useEffect(() => { load() }, [])

  const save = async (e) => {
    e.preventDefault()
    setBusy(true)
    setError(null)
    setSaved(false)
    try { setForm(await api.put('/profile', form)); setSaved(true) } catch (err) { setError(err) } finally { setBusy(false) }
  }

  return (
    <div className="page">
      <h1 className="page-title">My details</h1>
      <p className="lead">These details are printed at the top of every CV you download. They are never sent to an AI model.</p>
      <Panel className="profile-form">
        {error && !form ? <ErrorNotice error={error} onRetry={load} /> : !form ? <Spinner label="Loading" /> : (
          <form onSubmit={save} className="stack">
            {FIELDS.map(([k, label, ph, hint]) => (
              <Field key={k} label={label} hint={hint}>
                <input value={form[k] || ''} placeholder={ph} onChange={(e) => { setSaved(false); setForm({ ...form, [k]: e.target.value }) }} />
              </Field>
            ))}
            <ErrorNotice error={error} compact />
            {saved && <div className="notice notice-ok">Saved. Your next CV download will use these details.</div>}
            <div className="row"><button className="btn btn-primary" disabled={busy}>{busy ? 'Saving' : 'Save details'}</button></div>
          </form>
        )}
      </Panel>
    </div>
  )
}
