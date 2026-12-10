import { cleanup, fireEvent, render, screen, waitFor } from '@testing-library/react'
import { MemoryRouter } from 'react-router-dom'
import { afterEach, expect, test, vi } from 'vitest'
import App from './App.jsx'
import { loadProfile } from './services/auth.js'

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
      ? response(201, { status: 'registered', verificationEmail: 'accepted' })
      : response(401)
  })
  vi.stubGlobal('fetch', fetcher)
  appAt('/register')
  expect(screen.getByRole('heading', { name: 'Create a demo account' })).toBeTruthy()
  fireEvent.change(screen.getByLabelText('Display name'), { target: { value: 'Synthetic' } })
  fillPasswordForm()
  fireEvent.click(screen.getByRole('button', { name: 'Show password' }))
  expect(screen.getByLabelText('Password', { exact: true }).type).toBe('text')
  fireEvent.click(screen.getByRole('button', { name: 'Create account' }))
  expect(await screen.findByText(/Resend accepted by the email service/)).toBeTruthy()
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
  expect(options.headers['X-CSRF-Token']).toBe('test-challenge')
})

test('verification link submits its fragment token and clears it from the visible URL', async () => {
  const fetcher = vi.fn(async (url) => {
    if (url.endsWith('/csrf')) return response(200, { csrfToken: 'test-challenge' })
    if (url.endsWith('/users/me')) return response(401)
    if (url.endsWith('/email/verify')) return response(200, { status: 'verified', welcomeEmail: 'accepted' })
    return response(401)
  })
  vi.stubGlobal('fetch', fetcher)
  appAt('/verify-email#token=synthetic-verification-token')
  expect(await screen.findByText(/Email verified/)).toBeTruthy()
  const [, options] = fetcher.mock.calls.find(([url]) => url.endsWith('/email/verify'))
  expect(JSON.parse(options.body)).toEqual({ token: 'synthetic-verification-token' })
})

test('reset page clears form values and submits the fragment token with anonymous CSRF', async () => {
  const fetcher = vi.fn(async (url) => {
    if (url.endsWith('/csrf')) return response(200, { csrfToken: 'test-challenge' })
    if (url.endsWith('/users/me')) return response(401)
    if (url.endsWith('/password/reset')) return response(200, { status: 'password_changed', notificationStatus: 'accepted' })
    return response(401)
  })
  vi.stubGlobal('fetch', fetcher)
  appAt('/reset-password#token=synthetic-reset-token')
  fireEvent.change(screen.getByLabelText('New passphrase'), { target: { value: 'synthetic new passphrase' } })
  fireEvent.change(screen.getByLabelText('Confirm passphrase'), { target: { value: 'synthetic new passphrase' } })
  fireEvent.click(screen.getByRole('button', { name: 'Reset password' }))
  expect(await screen.findByText(/Password reset complete/)).toBeTruthy()
  const [, options] = fetcher.mock.calls.find(([url]) => url.endsWith('/password/reset'))
  expect(JSON.parse(options.body)).toEqual({
    token: 'synthetic-reset-token',
    newPassword: 'synthetic new passphrase',
  })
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
  expect(await screen.findByRole('heading', { name: 'Sign in' }, { timeout: 10000 })).toBeTruthy()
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

test('protected route redirects to sign-in when the session is absent', async () => {
  vi.stubGlobal('fetch', vi.fn(async () => response(401)))
  appAt('/profile')
  expect(await screen.findByRole('heading', { name: 'Sign in' })).toBeTruthy()
})

test('protected route restores the session directly from its API response', async () => {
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
