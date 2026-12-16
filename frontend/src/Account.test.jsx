import { cleanup, fireEvent, render, screen, waitFor } from '@testing-library/react'
import { StrictMode } from 'react'
import { MemoryRouter } from 'react-router-dom'
import { afterEach, expect, test, vi } from 'vitest'
import App from './App.jsx'
import { loadProfile } from './services/auth.js'
import { googleMessage } from './pages/AccountPages.jsx'

const profile = { id: 'demo', displayName: 'From the API', email: 'sample@example.com', emailVerified: false }
const dashboard = {
  summary: {
    totalAnalyses: 0, messages: 0, audio: 0, financial: 0, suspiciousIncidents: 0,
    beneficiaries: 0, simulatedPayments: 0, pendingReviews: 0,
  },
  timeline: [],
  indicatorCategories: [],
  paymentStates: [],
  recentIncidents: [],
  activity: [],
}
const response = (status, body, retry = null) => ({
  ok: status >= 200 && status < 300, status, json: async () => body, headers: { get: () => retry },
})

function appAt(path) {
  render(<MemoryRouter initialEntries={[path]}><App /></MemoryRouter>)
}

function strictAppAt(path) {
  render(<StrictMode><MemoryRouter initialEntries={[path]}><App /></MemoryRouter></StrictMode>)
}

function fillPasswordForm() {
  fireEvent.change(screen.getByLabelText('Email address'), { target: { value: 'sample@example.com' } })
  fireEvent.change(screen.getByLabelText('Password', { exact: true }), { target: { value: 'synthetic passphrase' } })
}

afterEach(() => {
  cleanup()
  vi.unstubAllGlobals()
  vi.restoreAllMocks()
})

test('registration renders useful fields and posts through the CSRF endpoint', async () => {
  const fetcher = vi.fn(async (url) => {
    if (url.endsWith('/csrf')) return response(200, { csrfToken: 'test-challenge' })
    return url.endsWith('/register')
      ? response(201, { status: 'registered', verificationEmail: 'requested' })
      : response(401)
  })
  vi.stubGlobal('fetch', fetcher)
  appAt('/register')
  expect(screen.getByRole('heading', { name: 'Create an account' })).toBeTruthy()
  fireEvent.change(screen.getByLabelText('Display name'), { target: { value: 'Synthetic' } })
  fillPasswordForm()
  fireEvent.change(screen.getByLabelText('Confirm password'), { target: { value: 'synthetic passphrase' } })
  fireEvent.click(screen.getByRole('checkbox'))
  fireEvent.click(screen.getByRole('button', { name: 'Show password' }))
  expect(screen.getByLabelText('Password', { exact: true }).type).toBe('text')
  fireEvent.click(screen.getByRole('button', { name: 'Create account' }))
  expect(await screen.findByText(/Firebase accepted the verification email request/i)).toBeTruthy()
  const [, options] = fetcher.mock.calls.find(([url]) => url.endsWith('/register'))
  expect(options.headers['X-CSRF-Token']).toBe('test-challenge')
})

test('forgot password uses a generic response and posts with anonymous CSRF', async () => {
  const fetcher = vi.fn(async (url) => {
    if (url.endsWith('/csrf')) return response(200, { csrfToken: 'test-challenge' })
    if (url.endsWith('/users/me')) return response(401)
    if (url.endsWith('/password/forgot')) return response(200, { status: 'accepted' })
    return response(401)
  })
  vi.stubGlobal('fetch', fetcher)
  appAt('/forgot-password')
  fireEvent.change(screen.getByLabelText('Email address'), { target: { value: 'sample@example.com' } })
  fireEvent.click(screen.getByRole('button', { name: 'Request password reset' }))
  expect(await screen.findByText(/response is the same/i)).toBeTruthy()
  expect(await screen.findByRole('status')).toBeTruthy()
  const [, options] = fetcher.mock.calls.find(([url]) => url.endsWith('/password/forgot'))
  expect(options.method).toBe('POST')
  expect(JSON.parse(options.body)).toEqual({ email: 'sample@example.com' })
  expect(options.headers['X-CSRF-Token']).toBe('test-challenge')
  expect(fetcher.mock.calls.filter(([url]) => url.endsWith('/users/me'))).toHaveLength(0)
})

test('forgot password prevents duplicate submits and preserves the address on service failure', async () => {
  let finishForgot
  const pendingForgot = new Promise(resolve => { finishForgot = resolve })
  const fetcher = vi.fn(async (url) => {
    if (url.endsWith('/csrf')) return response(200, { csrfToken: 'test-challenge' })
    if (url.endsWith('/users/me')) return response(401)
    if (url.endsWith('/password/forgot')) return pendingForgot
    return response(401)
  })
  vi.stubGlobal('fetch', fetcher)
  appAt('/forgot-password')
  const email = screen.getByLabelText('Email address')
  fireEvent.change(email, { target: { value: 'sample@example.com' } })
  const button = screen.getByRole('button', { name: 'Request password reset' })
  const form = button.closest('form')
  fireEvent.submit(form)
  fireEvent.submit(form)
  await waitFor(() => expect(fetcher.mock.calls.filter(([url]) => url.endsWith('/password/forgot'))).toHaveLength(1))
  expect(button.disabled).toBe(true)
  expect(await screen.findByRole('status')).toBeTruthy()
  finishForgot(response(503, {}))
  expect((await screen.findByRole('alert')).textContent).toMatch(/local services/i)
  expect(email.value).toBe('sample@example.com')
})

test('email verification explains that Firebase uses its hosted action page', () => {
  appAt('/verify-email')
  expect(screen.getByText(/Firebase opens its hosted verification page/i)).toBeTruthy()
  expect(screen.getByRole('link', { name: 'Return to sign in' })).toBeTruthy()
})

test('sign-in explains when Firebase requires email verification', async () => {
  vi.stubGlobal('fetch', vi.fn(async (url) => {
    if (url.endsWith('/csrf')) return response(200, { csrfToken: 'test-challenge' })
    if (url.endsWith('/users/me')) return response(401)
    if (url.endsWith('/login')) {
      return response(403, { error: { code: 'email_unverified' } })
    }
    return response(401)
  }))
  appAt('/login')
  fillPasswordForm()
  fireEvent.click(screen.getByRole('button', { name: 'Sign in' }))
  expect((await screen.findByRole('alert')).textContent).toMatch(/Verify your email address/)
})

test('reset information directs the user to Firebase hosted password recovery', () => {
  appAt('/reset-password')
  expect(screen.getByText(/Firebase opens its hosted reset page/i)).toBeTruthy()
  expect(screen.getByRole('link', { name: 'Return to sign in' })).toBeTruthy()
})

test('Firebase reset continuation submits its one-time session revocation receipt', async () => {
  const state = 'A'.repeat(43)
  const fetcher = vi.fn(async (url) => {
    if (url.endsWith('/csrf')) return response(200, { csrfToken: 'test-challenge' })
    if (url.endsWith('/users/me')) return response(401)
    if (url.endsWith('/firebase-config')) return response(503, {})
    if (url.endsWith('/password/reset/complete')) return response(200, { status: 'password_reset_completed' })
    return response(401)
  })
  vi.stubGlobal('fetch', fetcher)
  appAt(`/login?passwordReset=1#state=${state}`)
  expect(await screen.findByText(/Password reset completed\. Existing TrustGate AI sessions were signed out/i)).toBeTruthy()
  const [, options] = fetcher.mock.calls.find(([url]) => url.endsWith('/password/reset/complete'))
  expect(JSON.parse(options.body)).toEqual({ state })
  expect(window.location.search).toBe('')
})

test('invalid Firebase reset receipt prompts for a fresh email without a futile retry', async () => {
  const state = 'B'.repeat(43)
  const fetcher = vi.fn(async (url) => {
    if (url.endsWith('/csrf')) return response(200, { csrfToken: 'test-challenge' })
    if (url.endsWith('/users/me')) return response(401)
    if (url.endsWith('/firebase-config')) return response(503, {})
    if (url.endsWith('/password/reset/complete')) return response(404, {})
    return response(401)
  })
  vi.stubGlobal('fetch', fetcher)
  appAt(`/login?passwordReset=1#state=${state}`)
  expect(await screen.findByText(/This password-reset link is invalid, expired, or already used/i)).toBeTruthy()
  expect(screen.getByRole('link', { name: 'Forgot password?' })).toBeTruthy()
  expect(screen.queryByRole('button', { name: 'Retry session security update' })).toBeNull()
})

test('successful sign-in shows the profile and logout clears the protected view', async () => {
  vi.stubGlobal('fetch', vi.fn(async (url) => {
    if (url.endsWith('/csrf')) return response(200, { csrfToken: 'test-challenge' })
    if (url.endsWith('/users/me')) return response(401)
    if (url.endsWith('/login')) return response(200, { profile })
    if (url.endsWith('/dashboard')) return response(200, dashboard)
    if (url.endsWith('/logout')) return response(204)
    return response(401)
  }))
  appAt('/login')
  fillPasswordForm()
  const password = screen.getByLabelText('Password', { exact: true })
  fireEvent.click(screen.getByRole('button', { name: 'Sign in' }))
  expect(password.value).toBe('')
  expect(await screen.findByRole('heading', { name: 'Security overview' }, { timeout: 10000 })).toBeTruthy()
  fireEvent.click(screen.getByRole('link', { name: 'Profile' }))
  expect(await screen.findByRole('heading', { name: 'Your profile' }, { timeout: 10000 })).toBeTruthy()
  expect(screen.getByText('Unverified')).toBeTruthy()
  fireEvent.click(screen.getByText('From the API', { selector: '.header-name' }))
  fireEvent.click(screen.getByRole('button', { name: 'Sign out' }))
  expect(await screen.findByRole('heading', { name: 'Welcome back' }, { timeout: 10000 })).toBeTruthy()
}, 15000)

test.each([
  [401, 'Email or password is incorrect.', null],
  [429, 'Try again in 19 seconds.', '19'],
  [503, 'Could not complete the request. Check the local services and try again.', null],
])('maps login HTTP %s to safe feedback', async (status, message, retry) => {
  vi.stubGlobal('fetch', vi.fn(async (url) => url.endsWith('/csrf')
    ? response(200, { csrfToken: 'test-challenge' }) : response(status, {}, retry)))
  appAt('/login')
  fillPasswordForm()
  fireEvent.click(screen.getByRole('button', { name: 'Sign in' }))
  expect((await screen.findByRole('alert')).textContent).toBe(message)
})

test('StrictMode skips protected profile requests when no session cookie exists', async () => {
  const fetcher = vi.fn(async () => response(401, { error: { code: 'authentication_required' } }))
  vi.stubGlobal('fetch', fetcher)
  strictAppAt('/login')
  expect(await screen.findByRole('heading', { name: 'Welcome back' })).toBeTruthy()
  await waitFor(() => expect(fetcher.mock.calls.filter(([url]) => url.endsWith('/users/me'))).toHaveLength(0))
})

test('Google sign-in displays actionable Firebase and backend authentication errors', () => {
  expect(googleMessage({ code: 'auth/operation-not-allowed' })).toMatch(/Google sign-in is not enabled/)
  expect(googleMessage({ code: 'auth/internal-error' })).toMatch(/OAuth redirect configuration/)
  expect(googleMessage({ status: 401, code: 'invalid_credentials' })).toMatch(/could not verify the Google sign-in/)
  expect(googleMessage({ status: 409, code: 'firebase_identity_conflict' })).toMatch(/original method or use account recovery/)
  expect(googleMessage({ code: 'auth/unknown-provider-error' })).toContain('auth/unknown-provider-error')
  expect(googleMessage({ status: 502 })).toContain('HTTP 502')
  expect(googleMessage(new TypeError())).toContain('TypeError')
  expect(googleMessage({})).toContain('unknown_error')
})

test('sign-in ignores repeated form submissions while the request is pending', async () => {
  let finishCsrf
  const csrfResponse = new Promise(resolve => { finishCsrf = resolve })
  const fetcher = vi.fn(async (url) => {
    if (url.endsWith('/csrf')) return csrfResponse
    return response(401, { error: { code: 'invalid_credentials' } })
  })
  vi.stubGlobal('fetch', fetcher)
  appAt('/login')
  fillPasswordForm()
  const form = screen.getByRole('button', { name: 'Sign in' }).closest('form')
  fireEvent.submit(form)
  fireEvent.submit(form)
  expect(fetcher.mock.calls.filter(([url]) => url.endsWith('/csrf'))).toHaveLength(1)
  finishCsrf(response(200, { csrfToken: 'test-challenge' }))
  expect((await screen.findByRole('alert')).textContent).toBe('Email or password is incorrect.')
  expect(fetcher.mock.calls.filter(([url]) => url.endsWith('/login'))).toHaveLength(1)
})

test('protected route redirects to sign-in when the session is absent', async () => {
  vi.stubGlobal('fetch', vi.fn(async () => response(401)))
  appAt('/profile')
  expect(await screen.findByRole('heading', { name: 'Welcome back' })).toBeTruthy()
})

test('protected route restores the session directly from its API response', async () => {
  vi.spyOn(document, 'cookie', 'get').mockReturnValue('__Host-tg-csrf=test')
  vi.stubGlobal('fetch', vi.fn(async () => response(200, profile)))
  appAt('/profile')
  expect(await screen.findByRole('heading', { name: 'Your profile' })).toBeTruthy()
  expect(screen.getAllByText('From the API')).toHaveLength(2)
  expect(screen.getByText('Unverified')).toBeTruthy()
})

test('protected route explains a session expiry after refresh is declined', async () => {
  vi.spyOn(document, 'cookie', 'get').mockReturnValue('__Host-tg-csrf=test')
  vi.stubGlobal('fetch', vi.fn(async () => response(401)))
  appAt('/profile')
  expect(await screen.findByText('Your session ended. Sign in again.')).toBeTruthy()
})

test('single flight shares a refresh across concurrent profile reads', async () => {
  vi.spyOn(document, 'cookie', 'get').mockReturnValue('__Host-tg-csrf=test')
  const fetcher = vi.fn(async (url) => {
    if (url.endsWith('/refresh')) {
      await new Promise((resolve) => setTimeout(resolve, 5))
      return response(200, { profile })
    }
    return response(401)
  })
  vi.stubGlobal('fetch', fetcher)
  expect(await Promise.all([loadProfile(), loadProfile()])).toEqual([profile, profile])
  await waitFor(() => expect(fetcher.mock.calls.filter(([url]) => url.endsWith('/refresh'))).toHaveLength(1))
})

test('expired session refreshes after only one profile probe', async () => {
  vi.spyOn(document, 'cookie', 'get').mockReturnValue('__Host-tg-csrf=expired')
  const fetcher = vi.fn(async () => response(401))
  vi.stubGlobal('fetch', fetcher)
  await expect(loadProfile()).rejects.toMatchObject({ status: 401 })
  expect(fetcher.mock.calls.filter(([url]) => url.endsWith('/users/me'))).toHaveLength(1)
  expect(fetcher.mock.calls.filter(([url]) => url.endsWith('/refresh'))).toHaveLength(1)
})

test('profile is rechecked when another tab rotates the shared session', async () => {
  let csrf = 'before-rotation'
  vi.spyOn(document, 'cookie', 'get').mockImplementation(() => `__Host-tg-csrf=${csrf}`)
  let profileReads = 0
  const fetcher = vi.fn(async (url) => {
    if (url.endsWith('/users/me')) {
      profileReads += 1
      if (profileReads === 1) {
        csrf = 'after-rotation'
        return response(401)
      }
      return response(200, profile)
    }
    return response(401)
  })
  vi.stubGlobal('fetch', fetcher)
  await expect(loadProfile()).resolves.toEqual(profile)
  expect(fetcher.mock.calls.filter(([url]) => url.endsWith('/users/me'))).toHaveLength(2)
  expect(fetcher.mock.calls.filter(([url]) => url.endsWith('/refresh'))).toHaveLength(0)
})
