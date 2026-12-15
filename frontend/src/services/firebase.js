import { getApp, getApps, initializeApp } from 'firebase/app'
import {
  GoogleAuthProvider,
  browserPopupRedirectResolver,
  getAuth,
  inMemoryPersistence,
  initializeAuth,
  linkWithCredential,
  setPersistence,
  signInWithEmailAndPassword,
  signInWithPopup,
  signOut,
} from 'firebase/auth'
import { apiFetch } from './api.js'

const APP_NAME = 'trustgate-ai-auth'
let authInstance
let preparation

export function prepareFirebaseAuth() {
  if (preparation) return preparation
  preparation = (async () => {
    const response = await apiFetch('/auth/firebase-config')
    if (!response.ok) throw new Error('firebase_config_unavailable')
    const config = await response.json()
    const app = getApps().some((item) => item.name === APP_NAME)
      ? getApp(APP_NAME)
      : initializeApp(config, APP_NAME)
    try {
      authInstance = initializeAuth(app, {
        persistence: inMemoryPersistence,
        popupRedirectResolver: browserPopupRedirectResolver,
      })
    } catch (error) {
      if (error?.code !== 'auth/already-initialized') throw error
      authInstance = getAuth(app)
      await setPersistence(authInstance, inMemoryPersistence)
    }
    await authInstance.authStateReady()
    return true
  })().catch((error) => {
    preparation = undefined
    throw error
  })
  return preparation
}

export function beginGoogleSignIn() {
  if (!authInstance) throw new Error('firebase_auth_not_ready')
  const provider = new GoogleAuthProvider()
  provider.setCustomParameters({ prompt: 'select_account' })
  const popup = signInWithPopup(authInstance, provider, browserPopupRedirectResolver)
  return popup.then(async (result) => ({
    idToken: await result.user.getIdToken(true),
    email: result.user.email ?? '',
  })).catch((error) => {
    if (error?.code === 'auth/account-exists-with-different-credential') {
      error.pendingGoogleCredential = GoogleAuthProvider.credentialFromError(error)
    }
    throw error
  })
}

export async function linkGoogleAfterPassword(email, password, pendingCredential) {
  if (!authInstance || !pendingCredential) throw new Error('firebase_auth_not_ready')
  const existing = await signInWithEmailAndPassword(authInstance, email, password)
  const linked = await linkWithCredential(existing.user, pendingCredential)
  return { idToken: await linked.user.getIdToken(true) }
}

export async function clearFirebaseClientSession() {
  if (authInstance?.currentUser) await signOut(authInstance)
}
