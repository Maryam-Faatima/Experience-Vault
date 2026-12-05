import { useCallback, useEffect, useState } from 'react'
import { Link, useNavigate } from 'react-router-dom'
import { useAuth } from '../context/AuthContext.jsx'
import { api } from '../api/client.js'
import ErrorNotice from '../components/ErrorNotice.jsx'
import { Spinner } from '../components/ui.jsx'

export default function Overview() {
  const nav = useNavigate()
  const { user } = useAuth()
  const [data, setData] = useState(null)
  const [error, setError] = useState(null)

  const load = useCallback(async () => {
    setError(null)
    try {
      const [entries, conflicts, versions, profile, stale, drift, proof] = await Promise.all([
        api.get('/entries'), api.get('/conflicts'), api.get('/cv/versions'), api.get('/profile').catch(() => ({})),
        api.get('/stale').catch(() => []),
        api.get('/drift').catch(() => null),
        api.get('/skills/verified').catch(() => null),
      ])
      setData({ entries, conflicts, versions, profile, stale, drift, proof })
    } catch (e) {
      setError(e)
    }
  }, [])
  useEffect(() => { load() }, [load])

  if (error) return <ErrorNotice error={error} onRetry={load} />
  if (!data) return <Spinner label="Loading your vault" />
  const confirmed = data.entries.filter((e) => e.status === 'confirmed')
  const pending = data.entries.filter((e) => e.status === 'pending')

  const reviewLeft = pending.length + data.conflicts.length
  const steps = [
    { n: 1, title: 'Import your evidence', to: '/import', cta: 'Import',
      text: data.entries.length ? `${data.entries.length} entries found so far. You can import more at any time.`
        : 'Upload your CV, add GitHub projects, or paste a project description.',
      done: data.entries.length > 0 },
    { n: 2, title: 'Review what was found', to: '/vault', cta: 'Review',
      text: data.entries.length === 0 ? 'Finish step 1 first.'
        : reviewLeft ? `${reviewLeft} item${reviewLeft === 1 ? '' : 's'} waiting. Check each one and press Confirm.`
          : 'Everything is confirmed. Only confirmed entries are used in a CV.',
      done: confirmed.length > 0 && reviewLeft === 0, locked: data.entries.length === 0 },
    { n: 3, title: 'Create a CV for a job', to: '/tailor', cta: 'Create a CV',
      text: confirmed.length === 0 ? 'Confirm at least one entry first.'
        : data.versions.length ? `${data.versions.length} CV${data.versions.length === 1 ? '' : 's'} made. Paste another job advert for a new one.`
          : 'Paste a job advert. The app writes a CV and checks every line against your evidence.',
      done: data.versions.length > 0, locked: confirmed.length === 0 },
    { n: 4, title: 'Update your GitHub profile', to: '/github', cta: 'Open', optional: true,
      text: 'Optional. Builds a profile README from your confirmed entries. Nothing is published until you approve it.',
      done: false },
  ]
  const nextStep = steps.find((st) => !st.done && !st.optional && !st.locked)
  const p = data.profile || {}
  const needsDetails = !p.phone && !p.city && !p.linkedin

  return (
    <div className="page">
      <div className="hello">
        <h1>Welcome{user?.name ? `, ${user.name.split(' ')[0]}` : ''}</h1>
        <p className="lead">Four steps take you from your documents to a CV that fits a job. Do them in order. Your next step is highlighted.</p>
      </div>
      <ol className="steps">
        {steps.map((st) => {
          const isNext = nextStep && nextStep.n === st.n
          return (
            <li key={st.n} className={`step ${st.done ? 'done' : ''} ${isNext ? 'next' : ''}`}>
              <span className="step-num" aria-hidden>{st.done ? '\u2713' : st.n}</span>
              <div>
                <h2>{st.title}
                  <span className="step-state">{st.done ? 'Done' : st.optional ? 'Optional' : isNext ? 'Do this next' : st.locked ? 'Waiting' : ''}</span>
                </h2>
                <p>{st.text}</p>
              </div>
              <button className={`btn ${isNext ? 'btn-primary' : 'btn-outline'}`} disabled={st.locked} onClick={() => nav(st.to)}>{st.cta}</button>
            </li>
          )
        })}
      </ol>
      {(data.stale || []).length > 0 && (
        <div className="notice notice-warn">
          <strong>Some of your CVs may be out of date.</strong>
          <ul>
            {data.stale.slice(0, 3).map((s) => (
              <li key={s.version_id}>CV for "{s.job}": {s.summary}{s.new_entries[0] ? ` ${s.new_entries[0].suggestion}` : ''}</li>
            ))}
          </ul>
          <Link to="/tailor">Create an updated CV</Link>
        </div>
      )}
      {data.drift && data.drift.comparable && (
        <div className={`notice ${data.drift.score < 100 ? 'notice-warn' : ''}`}>
          <strong>Profile drift: {data.drift.score}/100.</strong> {data.drift.summary}
          <ul>
            {data.drift.findings.slice(0, 4).map((f, i) => <li key={i}>{f.suggestion}</li>)}
          </ul>
        </div>
      )}
      {data.proof && data.proof.total > 0 && (
        <div className="notice">
          <strong>Skill evidence: {data.proof.verified_pct}% verified.</strong> {data.proof.summary}
          <ul>
            {data.proof.skills.filter((k) => k.status !== 'verified').slice(0, 5).map((k) => (
              <li key={k.skill}>{k.skill}: {k.status === 'unsupported' ? 'no evidence linked' : 'only stated by you, no source text shows it'}</li>
            ))}
          </ul>
        </div>
      )}
      {needsDetails && (
        <div className="notice notice-warn">
          Your CV has no contact details yet. <Link to="/profile">Add your phone, city and links</Link> so they print at the top.
        </div>
      )}
    </div>
  )
}
