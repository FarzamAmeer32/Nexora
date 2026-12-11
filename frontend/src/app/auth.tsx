import { createContext, useCallback, useContext, useEffect, useMemo, useState, type ReactNode } from 'react'
import { useQueryClient } from '@tanstack/react-query'
import { api, onUnauthorized, refreshAccessToken, tokenStore, type User } from '@/lib/api/client'

type AuthState = {
  user: User | null
  loading: boolean
  sessionExpired: boolean
  login: (email: string, password: string) => Promise<void>
  logout: () => Promise<void>
  can: (permission: string) => boolean
}

const AuthContext = createContext<AuthState | null>(null)

export function AuthProvider({ children }: { children: ReactNode }) {
  const qc = useQueryClient()
  const [user, setUser] = useState<User | null>(null)
  const [loading, setLoading] = useState(true)
  const [sessionExpired, setSessionExpired] = useState(false)

  const clear = useCallback(() => {
    tokenStore.clear()
    setUser(null)
    qc.clear()
  }, [qc])

  // On page load there is no access token in memory: renew it from the refresh cookie, if any.
  useEffect(() => {
    refreshAccessToken()
      .then((ok) => (ok ? api<User>('/auth/me').then(setUser) : undefined))
      .catch(() => tokenStore.clear())
      .finally(() => setLoading(false))
  }, [])

  useEffect(() => onUnauthorized(() => { setSessionExpired(true); clear() }), [clear])

  const login = useCallback(async (email: string, password: string) => {
    const res = await api<{ access_token: string }>('/auth/login', { method: 'POST', body: JSON.stringify({ email, password }) })
    tokenStore.set(res.access_token)
    setSessionExpired(false)
    setUser(await api<User>('/auth/me'))
  }, [])

  const logout = useCallback(async () => {
    try { await api('/auth/logout', { method: 'POST' }) } catch { /* token may already be invalid */ }
    clear()
  }, [clear])

  const can = useCallback((permission: string) => (user?.permissions ?? []).includes(permission), [user])

  const value = useMemo(() => ({ user, loading, sessionExpired, login, logout, can }), [user, loading, sessionExpired, login, logout, can])
  return <AuthContext.Provider value={value}>{children}</AuthContext.Provider>
}

// eslint-disable-next-line react-refresh/only-export-components
export function useAuth() {
  const ctx = useContext(AuthContext)
  if (!ctx) throw new Error('useAuth must be used inside AuthProvider')
  return ctx
}
