import { useCallback, useEffect, useRef, useState } from 'react'
import {
  exchangeGoogleIdentity,
  loadProfile,
  migrateGoogleIdentity,
  protectedRequest,
  sessionCsrf,
  signIn,
  signOut,
} from '../services/auth.js'

export default function useAccount() {
  const [account, setAccount] = useState({ profile: null, pending: true, problem: null })
  const version = useRef(0)
  const restoration = useRef(null)
  const invalidate = useCallback(() => { version.current += 1 }, [])

  const restore = useCallback(async () => {
    const current = ++version.current
    const hadSession = Boolean(sessionCsrf())
    if (!hadSession) {
      if (current === version.current) setAccount({ profile: null, pending: false, problem: null })
      return
    }
    const update = (result) => {
      if (current !== version.current) return
      if (result.error) {
        const problem = result.error.status === 401 ? 'expired' : result.error
        setAccount({ profile: null, pending: false, problem })
      } else {
        setAccount({ profile: result.profile, pending: false, problem: null })
      }
    }

    if (restoration.current) {
      update(await restoration.current)
      return
    }

    const pending = loadProfile()
      .then(profile => ({ profile }))
      .catch(error => ({ error }))
      .finally(() => {
        if (restoration.current === pending) restoration.current = null
      })
    restoration.current = pending
    update(await pending)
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

  async function loginGoogle(idToken) {
    const current = ++version.current
    const { profile } = await exchangeGoogleIdentity(idToken)
    if (current === version.current) setAccount({ profile, pending: false, problem: null })
  }

  async function migrateGoogle(idToken, existingPassword) {
    const current = ++version.current
    const { profile } = await migrateGoogleIdentity(idToken, existingPassword)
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

  return { ...account, login, loginGoogle, migrateGoogle, logout, restore, updateProfile }
}
