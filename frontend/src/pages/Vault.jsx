import { useCallback, useEffect, useState } from 'react'
import usePersistentState, { clearDraft } from '../hooks/usePersistentState.js'
import { api } from '../api/client.js'
import ErrorNotice from '../components/ErrorNotice.jsx'
import { Empty, Field, KindDot, Panel, Spinner } from '../components/ui.jsx'

const KIND_LABEL = { work: 'Experience', project: 'Projects', education: 'Education', certificate: 'Certificates', award: 'Honors' }
const KIND_ORDER = ['Experience', 'Projects', 'Education', 'Certificates', 'Honors']
// One tab per section the person's own CV has: the standard ones that have entries, then their own headings (Languages, Interests...).
const sectionOf = (e) => (e.kind === 'other' ? (e.section || 'Other') : KIND_LABEL[e.kind] || 'Other')

const FIELDS = ['title', 'section', 'role', 'organisation', 'start', 'end', 'url']

function EntryEditor({ entry, onSaved, onCancel, onDelete }) {
  const draftKey = `vault:edit:${entry.id}`
  const [form, setForm] = usePersistentState(draftKey, () => ({ ...entry, tech_stack: (entry.tech_stack || []).join(', ') }))
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState(null)
  const save = async (confirmToo) => {
    setBusy(true)
    setError(null)
    try {
      const fields = Object.fromEntries(FIELDS.map((k) => [k, form[k] || null]))
      fields.title = form.title
      fields.description = form.description || ''
      fields.tech_stack = form.tech_stack.split(',').map((s) => s.trim()).filter(Boolean)
      await api.patch(`/entries/${entry.id}`, fields)
      if (confirmToo) await api.post(`/entries/${entry.id}/confirm`)
      clearDraft(draftKey)
      onSaved()
    } catch (e) { setError(e) } finally { setBusy(false) }
  }
  return (
    <div className="editor">
      <div className="form-grid">
        {FIELDS.map((k) => (
          <Field key={k} label={k[0].toUpperCase() + k.slice(1)} hint={k === 'start' || k === 'end' ? 'YYYY or YYYY-MM' : ''}>
            <input value={form[k] || ''} onChange={(e) => setForm({ ...form, [k]: e.target.value })}
              aria-invalid={entry.missing?.includes(k)} />
          </Field>
        ))}
      </div>
      <Field label="Description"><textarea rows={3} value={form.description || ''} onChange={(e) => setForm({ ...form, description: e.target.value })} /></Field>
      <Field label="Technologies" hint="Comma separated"><input value={form.tech_stack} onChange={(e) => setForm({ ...form, tech_stack: e.target.value })} /></Field>
      {entry.sources?.find((s) => s.span) && <p className="quote">From the source: “{entry.sources.find((s) => s.span).span}”</p>}
      <ErrorNotice error={error} compact />
      <div className="row">
        <button className="btn btn-primary" disabled={busy} onClick={() => save(entry.status !== 'confirmed')}>
          {entry.status === 'confirmed' ? 'Save changes' : 'Save and confirm'}
        </button>
        <button className="btn btn-ghost" onClick={() => { clearDraft(draftKey); onCancel() }}>Cancel</button>
        {onDelete && <button className="btn btn-ghost danger" style={{ marginLeft: 'auto' }} disabled={busy} onClick={onDelete}>Delete entry</button>}
      </div>
    </div>
  )
}

export default function Vault() {
  const [tab, setTab] = usePersistentState('vault:tab', 'pending')
  const [entries, setEntries] = useState(null)
  const [section, setSection] = usePersistentState('vault:section', 'all')
  const [conflicts, setConflicts] = useState([])
  const [open, setOpen] = usePersistentState('vault:open', null)
  const [error, setError] = useState(null)

  const load = useCallback(async () => {
    setError(null)
    try {
      const [e, c] = await Promise.all([api.get('/entries'), api.get('/conflicts')])
      setEntries(e)
      setConflicts(c)
    } catch (err) { setError(err) }
  }, [])
  useEffect(() => { load() }, [load])

  const act = async (fn) => {
    setError(null)
    try { await fn(); await load() } catch (e) { setError(e) }
  }
  if (!entries && !error) return <Spinner label="Loading entries" />
  const statusOk = (e) => tab === 'all' || e.status === tab
  const inSection = (e) => section === 'all' || section === 'skills' || sectionOf(e) === section
  const list = (entries || []).filter((e) => statusOk(e) && inSection(e))
  const names = [...new Set((entries || []).map(sectionOf))]
  const sectionNames = [...KIND_ORDER.filter((n) => names.includes(n)), ...names.filter((n) => !KIND_ORDER.includes(n))]
  const countOf = (n) => (entries || []).filter((e) => sectionOf(e) === n).length
  const skillMap = {}
  ;(entries || []).filter(statusOk).forEach((e) => (e.tech_stack || []).forEach((t) => {
    const key = t.trim().toLowerCase()
    if (!key) return
    ;(skillMap[key] ||= { name: t.trim(), from: [] }).from.push(e.title)
  }))
  const skills = Object.values(skillMap).sort((a, b) => b.from.length - a.from.length || a.name.localeCompare(b.name))
  const byPair = conflicts.reduce((m, c) => { const k = `${c.entry_id}-${c.incoming_id}`; (m[k] ||= []).push(c); return m }, {})

  return (
    <div className="page">
      <h1 className="page-title">Review your entries</h1>
      <div className="tabs" role="tablist">
        {[['all', `All (${(entries || []).length})`], ['pending', 'To review'], ['confirmed', 'Confirmed'], ['conflicts', `Conflicts (${conflicts.length})`]].map(([k, l]) => (
          <button key={k} role="tab" aria-selected={tab === k} className={`tab ${tab === k ? 'active' : ''}`} onClick={() => setTab(k)}>{l}</button>
        ))}
      </div>
      {tab !== 'conflicts' && (
        <div className="tabs" role="tablist" aria-label="CV section">
          {[['all', `Everything (${(entries || []).length})`],
            ...sectionNames.map((n) => [n, `${n} (${countOf(n)})`]),
            ...(skills.length ? [['skills', `Skills (${skills.length})`]] : [])].map(([k, l]) => (
            <button key={k} role="tab" aria-selected={section === k} className={`tab ${section === k ? 'active' : ''}`} onClick={() => setSection(k)}>{l}</button>
          ))}
        </div>
      )}
      <ErrorNotice error={error} onRetry={load} />
      {tab !== 'conflicts' && section === 'skills' ? (
        <Panel>
          {skills.length === 0 ? <Empty title="No skills yet">Skills come from the technologies listed on your entries.</Empty> : (
            <table className="table">
              <thead><tr><th>Skill</th><th>Evidence</th></tr></thead>
              <tbody>{skills.map((k) => (
                <tr key={k.name}><td><strong>{k.name}</strong></td><td className="muted small">{k.from.length} {k.from.length === 1 ? 'entry' : 'entries'}: {k.from.slice(0, 4).join(', ')}{k.from.length > 4 ? ', ...' : ''}</td></tr>
              ))}</tbody>
            </table>
          )}
        </Panel>
      ) : tab === 'conflicts' ? (
        <Panel>
          {Object.keys(byPair).length === 0 ? <Empty title="No conflicts">When two sources disagree about the same experience, you choose here.</Empty> :
            Object.entries(byPair).map(([k, rows]) => {
              const [keep, inc] = k.split('-').map(Number)
              return (
                <div key={k} className="conflict">
                  <table className="table">
                    <thead><tr><th>Field</th><th>In your vault</th><th>From the new import</th></tr></thead>
                    <tbody>{rows.map((c) => <tr key={c.id}><td>{c.field}</td><td>{c.existing}</td><td>{c.incoming}</td></tr>)}</tbody>
                  </table>
                  <div className="row">
                    <button className="btn btn-outline" onClick={() => act(() => api.post('/entries/merge', { keep_id: keep, incoming_id: inc, resolutions: Object.fromEntries(rows.map((c) => [c.field, 'a'])) }))}>Keep vault values</button>
                    <button className="btn btn-primary" onClick={() => act(() => api.post('/entries/merge', { keep_id: keep, incoming_id: inc, resolutions: Object.fromEntries(rows.map((c) => [c.field, 'b'])) }))}>Use new values</button>
                  </div>
                </div>
              )
            })}
        </Panel>
      ) : (
        <Panel>
          {list.length === 0 ? (
            <Empty title={tab === 'pending' ? 'Nothing to review' : tab === 'all' ? 'No entries yet' : 'No confirmed entries yet'}>
              {tab === 'pending' || tab === 'all' ? 'Import a CV or repositories to fill the vault.' : 'Confirm entries from the review tab to use them in CVs.'}
            </Empty>
          ) : (
            <ul className="entries">
              {list.map((e) => (
                <li key={e.id}>
                  <div className="entry-row" onClick={() => setOpen(open === e.id ? null : e.id)}>
                    <KindDot kind={e.kind} />
                    <div className="grow">
                      <strong>{e.title}</strong>
                      <span className="muted small"> {[e.role, e.organisation].filter(Boolean).join(', ')} {e.start || '?'} to {e.end || 'now'}</span>
                      {tab === 'all' && <span className={`small ${e.status === 'confirmed' ? 'muted' : 'orange'}`}> ({e.status})</span>}
                      {e.missing?.length > 0 && <div className="small orange">Missing: {e.missing.join(', ')}</div>}
                    </div>
                    {e.status === 'pending' && e.missing?.length === 0 && (
                      <button className="btn btn-primary" onClick={(ev) => { ev.stopPropagation(); act(() => api.post(`/entries/${e.id}/confirm`)) }}>Confirm</button>
                    )}
                    <button className="btn btn-ghost" onClick={(ev) => { ev.stopPropagation(); setOpen(open === e.id ? null : e.id) }}>{open === e.id ? 'Close' : 'Edit'}</button>
                  </div>
                  {open === e.id && <EntryEditor entry={e} onSaved={() => { setOpen(null); load() }} onCancel={() => setOpen(null)}
                    onDelete={() => { if (window.confirm(`Delete "${e.title}"? This cannot be undone.`)) { clearDraft(`vault:edit:${e.id}`); setOpen(null); act(() => api.del(`/entries/${e.id}`)) } }} />}
                </li>
              ))}
            </ul>
          )}
        </Panel>
      )}
    </div>
  )
}
