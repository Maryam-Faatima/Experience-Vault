// One place that talks to the API. Every failure becomes an ApiError with a `kind`, a plain
// `message`, a `hint` that says what to do, and (for server errors) the backend's `code` and `details`.

export const API_URL = (import.meta.env.VITE_API_URL || 'http://localhost:8000').replace(/\/$/, '')
const TOKEN_KEY = 'ev_token'

export const tokenStore = {
  get: () => { try { return localStorage.getItem(TOKEN_KEY) } catch { return null } },
  set: (t) => { try { localStorage.setItem(TOKEN_KEY, t) } catch { /* private mode */ } },
  clear: () => { try { localStorage.removeItem(TOKEN_KEY) } catch { /* private mode */ } },
}

export class ApiError extends Error {
  constructor({ kind, code, message, hint = '', source = 'api', status = 0, retryAfter = null, details = null }) {
    super(message)
    Object.assign(this, { kind, code, hint, source, status, retryAfter, details })
  }
}

// Free hosting puts the API to sleep when idle, and the first request can take up to a minute.
// While it boots, the host answers without CORS headers, so fetch() fails. We poll /health until
// it answers properly, then retry the original request once.
const sleep = (ms) => new Promise((r) => setTimeout(r, ms))
let waking = null
export function wakeApi(maxMs = 75000) {
  if (waking) return waking
  window.dispatchEvent(new CustomEvent('ev-waking', { detail: true }))
  waking = (async () => {
    const until = Date.now() + maxMs
    while (Date.now() < until) {
      try {
        const ctrl = new AbortController()
        const t = setTimeout(() => ctrl.abort(), 8000)
        const res = await fetch(`${API_URL}/health`, { signal: ctrl.signal })
        clearTimeout(t)
        if (res.status < 500) return true
      } catch { /* still starting */ }
      await sleep(2500)
    }
    return false
  })().finally(() => {
    waking = null
    window.dispatchEvent(new CustomEvent('ev-waking', { detail: false }))
  })
  return waking
}
export const warmUp = () => { try { fetch(`${API_URL}/health`, { mode: 'no-cors' }).catch(() => {}) } catch { /* ignore */ } }

let onUnauthorized = () => {}
export const setUnauthorizedHandler = (fn) => { onUnauthorized = fn }

// Works out WHY the server could not be reached. fetch() only says "Failed to fetch", so we probe.
async function diagnoseNetworkFailure() {
  if (typeof navigator !== 'undefined' && navigator.onLine === false) {
    return new ApiError({
      kind: 'offline', code: 'client_offline', source: 'network',
      message: 'Your device is offline.',
      hint: 'Reconnect to the internet or your local network, then try again.',
    })
  }
  const pageOrigin = window.location.origin
  if (window.location.protocol === 'https:' && API_URL.startsWith('http:')) {
    return new ApiError({
      kind: 'mixed_content', code: 'mixed_content', source: 'network',
      message: 'This page is served over HTTPS but the API address uses HTTP, so the browser blocks it.',
      hint: `Serve the API over HTTPS, or set VITE_API_URL to an https:// address. Current: ${API_URL}`,
    })
  }
  try {
    // An opaque "no-cors" request succeeds whenever something answers at that address.
    const ctrl = new AbortController()
    const t = setTimeout(() => ctrl.abort(), 4000)
    await fetch(`${API_URL}/health`, { mode: 'no-cors', signal: ctrl.signal })
    clearTimeout(t)
    return new ApiError({
      kind: 'cors', code: 'cors_blocked', source: 'network',
      message: 'The API server is running, but the browser blocked its reply.',
      hint: `Usually CORS: add ${pageOrigin} to CORS_ORIGINS in the API's .env and restart the API. `
        + 'If other pages work and only this action fails, the API crashed on it: check the terminal running the API for the error.',
    })
  } catch {
    return new ApiError({
      kind: 'unreachable', code: 'api_unreachable', source: 'network',
      message: `Nothing is answering at ${API_URL}.`,
      hint: 'The API server is not running, is on a different port, or a firewall blocks it. '
        + 'Start it from the project folder with: uvicorn app.api:app --port 8000. '
        + 'If it runs elsewhere, set VITE_API_URL in frontend/.env and restart npm run dev.',
    })
  }
}

function fromEnvelope(status, body, retryHeader) {
  const e = body && body.error ? body.error : null
  if (e) {
    return new ApiError({
      kind: 'http', status, code: e.code, message: e.message, hint: e.hint || '', source: e.source || 'api',
      retryAfter: e.retry_after ?? (retryHeader ? Number(retryHeader) : null), details: e.details || null,
    })
  }
  const generic = {
    502: 'A gateway between you and the API failed.', 503: 'The API is temporarily unavailable.',
    504: 'The API gateway timed out.', 500: 'The API crashed while handling the request.',
  }
  return new ApiError({
    kind: 'http', status, code: `http_${status}`, message: generic[status] || `The API returned HTTP ${status}.`,
    hint: status >= 500 ? 'Check the terminal running the API server for the traceback.' : '',
  })
}

export async function request(path, { method = 'GET', json, form, timeout = 120000, raw = false, auth = true } = {}) {
  const headers = {}
  const token = tokenStore.get()
  if (auth && token) headers.Authorization = `Bearer ${token}`
  let body
  if (json !== undefined) { headers['Content-Type'] = 'application/json'; body = JSON.stringify(json) }
  if (form) body = form

  const ctrl = new AbortController()
  const timer = setTimeout(() => ctrl.abort(), timeout)
  let res
  try {
    try {
      res = await fetch(`${API_URL}${path}`, { method, headers, body, signal: ctrl.signal })
    } catch (first) {
      if (first.name === 'AbortError' || path === '/health' || !(await wakeApi())) throw first
      res = await fetch(`${API_URL}${path}`, { method, headers, body, signal: ctrl.signal })
    }
  } catch (err) {
    clearTimeout(timer)
    if (err.name === 'AbortError') {
      throw new ApiError({
        kind: 'timeout', code: 'client_timeout', source: 'network',
        message: `The API did not answer within ${Math.round(timeout / 1000)} seconds.`,
        hint: 'The server is reachable but slow, usually because a model is taking long. Try again, or use a shorter document.',
      })
    }
    throw await diagnoseNetworkFailure()
  }
  clearTimeout(timer)

  if (res.ok) {
    if (raw) return res
    const type = res.headers.get('content-type') || ''
    return type.includes('json') ? res.json() : res.text()
  }
  let parsed = null
  try { parsed = await res.json() } catch { /* not JSON */ }
  const error = fromEnvelope(res.status, parsed, res.headers.get('retry-after'))
  if (res.status === 401 && auth) onUnauthorized(error)
  throw error
}

export const api = {
  get: (p, o) => request(p, o),
  post: (p, json, o) => request(p, { ...o, method: 'POST', json }),
  patch: (p, json, o) => request(p, { ...o, method: 'PATCH', json }),
  put: (p, json, o) => request(p, { ...o, method: 'PUT', json }),
  del: (p, o) => request(p, { ...o, method: 'DELETE' }),
  upload: (p, form, o) => request(p, { ...o, method: 'POST', form }),
}

export async function download(path, filename) {
  const res = await request(path, { raw: true })
  const blob = await res.blob()
  const url = URL.createObjectURL(blob)
  const a = document.createElement('a')
  a.href = url
  a.download = filename
  document.body.appendChild(a)
  a.click()
  a.remove()
  setTimeout(() => URL.revokeObjectURL(url), 2000)
}
