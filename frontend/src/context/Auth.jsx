import { createContext, useContext, useEffect, useState } from 'react'
import { AUTH_KEY } from '../config/auth'
import { apiLogin, apiMe, setAuthToken } from '../utils/api'

const AuthContext = createContext(null)

// Login dicek di SERVER. Browser hanya menyimpan token (JWT) + profil dari server.
export function AuthProvider({ children }) {
  const [user, setUser] = useState(null)
  const [ready, setReady] = useState(false)

  const logout = () => {
    setUser(null); setAuthToken(null)
    try { localStorage.removeItem(AUTH_KEY) } catch { /* ignore */ }
  }

  useEffect(() => {
    let saved = null
    try { saved = JSON.parse(localStorage.getItem(AUTH_KEY) || 'null') } catch { /* ignore */ }
    if (!saved?.token) { setReady(true); return }
    setAuthToken(saved.token)
    // revalidasi ke server: token masih berlaku & peran terbaru
    apiMe().then(u => {
      setUser(u)
      try { localStorage.setItem(AUTH_KEY, JSON.stringify({ token: saved.token, user: u })) } catch { /* ignore */ }
    }).catch(() => logout()).finally(() => setReady(true))
  }, [])

  useEffect(() => {
    const h = () => logout()                     // token kedaluwarsa / ditolak (401) dari mana pun
    window.addEventListener('auth:expired', h)
    return () => window.removeEventListener('auth:expired', h)
  }, [])

  // return: { ok: true } | { ok: false, message }
  const login = async (username, password) => {
    try {
      const r = await apiLogin(username, password)
      setAuthToken(r.token); setUser(r.user)
      try { localStorage.setItem(AUTH_KEY, JSON.stringify({ token: r.token, user: r.user })) } catch { /* ignore */ }
      return { ok: true }
    } catch (e) {
      const st = e?.response?.status
      const msg = e?.response?.data?.detail
      if (st === 401) return { ok: false, message: 'Username atau password salah.' }
      if (st === 429) return { ok: false, message: msg || 'Terlalu banyak percobaan. Coba lagi nanti.' }
      if (!e?.response) return { ok: false, message: 'Server tidak dapat dihubungi.' }
      return { ok: false, message: msg || 'Login gagal.' }
    }
  }

  return (
    <AuthContext.Provider value={{ user, ready, login, logout }}>
      {children}
    </AuthContext.Provider>
  )
}

export const useAuth = () => useContext(AuthContext)
