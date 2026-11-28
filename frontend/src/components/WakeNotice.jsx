import { useEffect, useState } from 'react'

// Shown while a sleeping free-tier API is starting (see wakeApi in api/client.js).
export default function WakeNotice() {
  const [on, setOn] = useState(false)
  useEffect(() => {
    const h = (e) => setOn(Boolean(e.detail))
    window.addEventListener('ev-waking', h)
    return () => window.removeEventListener('ev-waking', h)
  }, [])
  if (!on) return null
  return (
    <div className="wake" role="status" aria-live="polite">
      <span className="spinner-dot" />
      <span><strong>Waking up the server.</strong> Free hosting sleeps when idle. This takes up to a minute, then your request continues on its own.</span>
    </div>
  )
}
