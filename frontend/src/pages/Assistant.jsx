import { useEffect, useRef, useState } from 'react'
import usePersistentState from '../hooks/usePersistentState.js'
import { api } from '../api/client.js'
import ErrorNotice from '../components/ErrorNotice.jsx'
import { Panel, Spinner } from '../components/ui.jsx'

const STARTERS = [
  'Which of my projects show backend experience?',
  'Do I fit a job asking for Python, Docker and AWS?',
  'Summarise my work history in three sentences.',
]

export default function Assistant() {
  const [msgs, setMsgs] = usePersistentState('assistant:msgs', [])
  const [input, setInput] = usePersistentState('assistant:input', '')
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState(null)
  const end = useRef(null)
  useEffect(() => { end.current?.scrollIntoView({ behavior: 'smooth', block: 'end' }) }, [msgs, busy])

  const ask = async (text) => {
    const q = (text ?? input).trim()
    if (!q || busy) return
    const history = msgs.map((m) => ({ role: m.role, content: m.content }))
    setMsgs((m) => [...m, { role: 'user', content: q }])
    setInput('')
    setBusy(true)
    setError(null)
    try {
      const r = await api.post('/assistant/chat', { message: q, history }, { timeout: 180000 })
      setMsgs((m) => [...m, { role: 'assistant', content: r.answer, meta: r }])
    } catch (e) {
      setError(e)
      setMsgs((m) => m.slice(0, -1))
      setInput(q)
    } finally { setBusy(false) }
  }

  return (
    <div className="page">
      <h1 className="page-title">Ask your vault</h1>
      <p className="lead">Answers come only from your confirmed entries. The assistant searches the vault, can call tools, and cites the entries it used.</p>
      <Panel className="chat">
        <div className="chat-log">
          {msgs.length === 0 && (
            <div className="starters">
              {STARTERS.map((s) => <button key={s} className="btn btn-outline" onClick={() => ask(s)}>{s}</button>)}
            </div>
          )}
          {msgs.map((m, i) => (
            <div key={i} className={`msg msg-${m.role}`}>
              <p>{m.content}</p>
              {m.meta && (
                <div className="msg-meta">
                  {m.meta.citations.map((c) => <span key={c.entry_id} className="tag tag-mint">{c.title}</span>)}
                  {m.meta.note && <span className="small orange">{m.meta.note}</span>}
                  <details>
                    <summary className="small muted">{m.meta.steps.length} steps, {m.meta.model_calls} model calls</summary>
                    <ol className="steps">
                      {m.meta.steps.map((s, j) => (
                        <li key={j}><code>{s.tool}</code> {s.auto ? '(automatic retrieval)' : JSON.stringify(s.args)}<div className="muted small">{s.observation}</div></li>
                      ))}
                    </ol>
                  </details>
                </div>
              )}
            </div>
          ))}
          {busy && <Spinner label="Searching your vault" />}
          <div ref={end} />
        </div>
        <ErrorNotice error={error} onRetry={() => ask()} compact />
        <form className="chat-input" onSubmit={(e) => { e.preventDefault(); ask() }}>
          <input value={input} onChange={(e) => setInput(e.target.value)} placeholder="Ask about your projects, skills or fit for a job" aria-label="Question" />
          <button className="btn btn-primary" disabled={busy || !input.trim()}>Ask</button>
        </form>
      </Panel>
    </div>
  )
}
