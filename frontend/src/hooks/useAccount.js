import { useCallback, useEffect, useRef, useState } from 'react'
import { loadProfile, protectedRequest, sessionCsrf, signIn, signOut } from '../services/auth.js'

export default function useAccount() {
  const [account, setAccount] = useState({ profile: null, pending: true, problem: null })
  const version = useRef(0)
  const invalidate = useCallback(() => { version.current += 1 }, [])

  const restore = useCallback(async () => {
    const current = ++version.current
    const hadSession = Boolean(sessionCsrf())
    try {
      const profile = await loadProfile()
      if (current === version.current) setAccount({ profile, pending: false, problem: null })
    } catch (error) {
      if (current === version.current) {
        const problem = error.status === 401 ? (hadSession ? 'expired' : null) : error
        setAccount({ profile: null, pending: false, problem })
      }
    }
  }, [])

  useEffect(() => {
    void restore()
    return invalidate
  }, [restore, invalidate])

  async function login(payload) {
    const current = ++version.current
    const { profile } = await signIn(payload)
    if (current === version.current) setAccount({ profile, pending: false, problem: null })
  }

  async function logout() {
    const current = ++version.current
    await signOut()
    if (current === version.current) setAccount({ profile: null, pending: false, problem: null })
  }

  async function updateProfile(payload) {
    const current = ++version.current
    const profile = await protectedRequest('/users/me', { method: 'PATCH', payload })
    if (current === version.current) setAccount({ profile, pending: false, problem: null })
    return profile
  }

  return { ...account, login, logout, restore, updateProfile }
}
