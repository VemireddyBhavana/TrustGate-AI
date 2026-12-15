import { beforeEach, expect, test, vi } from 'vitest'

const mocks = vi.hoisted(() => ({
  apiFetch: vi.fn(),
  app: {},
  auth: { authStateReady: vi.fn() },
  browserPopupRedirectResolver: { name: 'browser-popup-resolver' },
  getApp: vi.fn(),
  getApps: vi.fn(),
  getAuth: vi.fn(),
  inMemoryPersistence: { name: 'in-memory-persistence' },
  initializeApp: vi.fn(),
  initializeAuth: vi.fn(),
  providerParameters: null,
  setPersistence: vi.fn(),
  signInWithPopup: vi.fn(),
  signOut: vi.fn(),
}))

vi.mock('firebase/app', () => ({
  getApp: mocks.getApp,
  getApps: mocks.getApps,
  initializeApp: mocks.initializeApp,
}))

vi.mock('firebase/auth', () => ({
  GoogleAuthProvider: class {
    setCustomParameters(parameters) {
      mocks.providerParameters = parameters
    }
  },
  browserPopupRedirectResolver: mocks.browserPopupRedirectResolver,
  getAuth: mocks.getAuth,
  inMemoryPersistence: mocks.inMemoryPersistence,
  initializeAuth: mocks.initializeAuth,
  linkWithCredential: vi.fn(),
  setPersistence: mocks.setPersistence,
  signInWithEmailAndPassword: vi.fn(),
  signInWithPopup: mocks.signInWithPopup,
  signOut: mocks.signOut,
}))

vi.mock('./api.js', () => ({ apiFetch: mocks.apiFetch }))

import { GoogleAuthProvider } from 'firebase/auth'
import { beginGoogleSignIn, prepareFirebaseAuth } from './firebase.js'

beforeEach(() => {
  vi.clearAllMocks()
  mocks.providerParameters = null
  mocks.getApps.mockReturnValue([])
  mocks.initializeApp.mockReturnValue(mocks.app)
  mocks.initializeAuth.mockReturnValue(mocks.auth)
  mocks.auth.authStateReady.mockResolvedValue(undefined)
  mocks.apiFetch.mockResolvedValue({
    ok: true,
    json: async () => ({
      apiKey: 'synthetic-web-api-key',
      authDomain: 'trustgate-test.firebaseapp.com',
      projectId: 'trustgate-test',
      appId: '1:123456:web:synthetic',
    }),
  })
  mocks.signInWithPopup.mockResolvedValue({
    user: {
      email: 'synthetic-owner@example.com',
      getIdToken: vi.fn().mockResolvedValue('synthetic-id-token'),
    },
  })
})

test('initializes Firebase with a browser popup resolver and passes it to Google popup sign-in', async () => {
  await prepareFirebaseAuth()

  expect(mocks.initializeAuth).toHaveBeenCalledWith(mocks.app, {
    persistence: mocks.inMemoryPersistence,
    popupRedirectResolver: mocks.browserPopupRedirectResolver,
  })

  await expect(beginGoogleSignIn()).resolves.toEqual({
    idToken: 'synthetic-id-token',
    email: 'synthetic-owner@example.com',
  })
  const [auth, provider, resolver] = mocks.signInWithPopup.mock.calls[0]
  expect(auth).toBe(mocks.auth)
  expect(provider).toBeInstanceOf(GoogleAuthProvider)
  expect(mocks.providerParameters).toEqual({ prompt: 'select_account' })
  expect(resolver).toBe(mocks.browserPopupRedirectResolver)
})
