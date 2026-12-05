import { useEffect, useState } from 'react'

// Drafts live in sessionStorage so text typed on one page survives switching tabs inside the app
// (React unmounts a page when you leave it, which used to throw away its state).
// They are cleared on logout and on login, and are never shared between browser tabs.
const PREFIX = 'ev:draft:'

export function clearDraft(key) {
  try { sessionStorage.removeItem(PREFIX + key) } catch { /* storage unavailable */ }
}

export function clearDrafts() {
  try {
    Object.keys(sessionStorage).filter((k) => k.startsWith(PREFIX)).forEach((k) => sessionStorage.removeItem(k))
  } catch { /* storage unavailable */ }
}

export default function usePersistentState(key, initial) {
  const full = PREFIX + key
  const [value, setValue] = useState(() => {
    try {
      const raw = sessionStorage.getItem(full)
      if (raw !== null) return JSON.parse(raw)
    } catch { /* ignore a broken or missing draft */ }
    return typeof initial === 'function' ? initial() : initial
  })
  useEffect(() => {
    try {
      if (value === undefined) sessionStorage.removeItem(full)
      else sessionStorage.setItem(full, JSON.stringify(value))
    } catch { /* storage full or unavailable: the page still works, it just forgets on switch */ }
  }, [full, value])
  return [value, setValue]
}
