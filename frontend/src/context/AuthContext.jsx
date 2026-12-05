import { createContext, useCallback, useContext, useEffect, useMemo, useState } from 'react'
import { api, setUnauthorizedHandler, tokenStore } from '../api/client.js'
import { clearDrafts } from '../hooks/usePersistentState.js'

const AuthContext = createContext(null)

export function AuthProvider({ children }) {
  const [user, setUser] = useState(null)
  const [checking, setChecking] = useState(Boolean(tokenStore.get()))
  const [sessionNote, setSessionNote] = useState('')
  const [bootError, setBootError] = useState(null)

  const logout = useCallback((note = '') => {
    tokenStore.clear()
    clearDrafts()
    setUser(null)
    setSessionNote(note)
  }, [])

  useEffect(() => {
    setUnauthorizedHandler((err) => logout(err.message))
  }, [logout])

  useEffect(() => {
    if (!tokenStore.get()) return
    api.get('/auth/me')
      .then((u) => { setUser(u); setBootError(null) })
      .catch((e) => { if (e.status !== 401) setBootError(e) })
      .finally(() => setChecking(false))
  }, [])

  const finish = (res) => {
    clearDrafts()
    tokenStore.set(res.token)
    setUser(res.user)
    setSessionNote('')
    setBootError(null)
  }
  const login = async (email, password) => finish(await api.post('/auth/login', { email, password }, { auth: false }))
  const signup = async (name, email, password) => finish(await api.post('/auth/signup', { name, email, password }, { auth: false }))

  const value = useMemo(() => ({ user, checking, login, signup, logout, sessionNote, bootError }),
    [user, checking, logout, sessionNote, bootError])
  return <AuthContext.Provider value={value}>{children}</AuthContext.Provider>
}

export const useAuth = () => useContext(AuthContext)
