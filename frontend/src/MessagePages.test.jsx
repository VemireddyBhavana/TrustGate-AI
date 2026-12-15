import { cleanup, fireEvent, render, screen } from '@testing-library/react'
import { MemoryRouter } from 'react-router-dom'
import { afterEach, expect, test, vi } from 'vitest'
import App from './App.jsx'

const fixture = { id: 'incident-example', source: 'sms', createdAt: '2026-12-09T00:00:00Z',
  latestAnalysis: {
    modelEvidence: { status: 'available', label: 'spam', score: 0.712, interpretation: 'Test score interpretation' },
    language: 'en', coverage: 'usable', credentialDisclosure: true,
    financialIntent: false, amounts: [], links: [],
    signals: [{ code: 'credential_request', title: 'Sensitive information request', severity: 'high',
      reason: 'Keep credentials private.', evidence: '<demo-tag>private wording</demo-tag>' }],
    recommendations: [{ code: 'protect', text: 'Keep your codes private.' }],
    limitations: ['Verify the request independently.'],
  },
}
const reply = (status, body) => ({ ok: status >= 200 && status < 300, status, json: async () => body, headers: { get: () => null } })

function visit(path, handler, signedIn = true) {
  vi.spyOn(document, 'cookie', 'get').mockReturnValue(signedIn ? '__Host-tg-csrf=test-token' : '')
  const fetcher = vi.fn((url, options) => {
    if (url.endsWith('/users/me')) return Promise.resolve(reply(signedIn ? 200 : 401, signedIn ? { displayName: 'Fixture owner' } : {}))
    return Promise.resolve(handler(url, options))
  })
  vi.stubGlobal('fetch', fetcher)
  render(<MemoryRouter initialEntries={[path]}><App /></MemoryRouter>)
  return fetcher
}

async function fill() {
  const input = await screen.findByRole('textbox', { name: 'Message' }, { timeout: 5000 })
  fireEvent.change(input, { target: { value: 'Please share your OTP' } })
  fireEvent.click(screen.getByRole('button', { name: 'Analyze message' }))
}

afterEach(() => {
  cleanup()
  vi.unstubAllGlobals()
  vi.restoreAllMocks()
})

test('scanner checks availability and sends input with CSRF while rendering evidence as text', async () => {
  vi.spyOn(document, 'cookie', 'get').mockReturnValue('__Host-tg-csrf=test-token')
  let deliver
  const fetcher = visit('/scan', (url) => url.endsWith('/availability') ? reply(200, { status: 'available' })
    : new Promise((resolve) => { deliver = resolve }))
  expect(await screen.findByText('Trained SMS spam model available.', {}, { timeout: 5000 })).toBeTruthy()
  expect(screen.getByRole('button', { name: 'Analyze message' }).disabled).toBe(true)
  const input = screen.getByRole('textbox', { name: 'Message' })
  fireEvent.change(input, { target: { value: 'a'.repeat(8001) } })
  expect(screen.getByRole('button', { name: 'Analyze message' }).disabled).toBe(true)
  await fill()
  expect(screen.getByText('Analyzing the submitted text…')).toBeTruthy()
  deliver(reply(201, fixture))
  expect(await screen.findByText('Uncalibrated spam score 0.712')).toBeTruthy()
  expect(screen.getByRole('button', { name: 'Download analysis report (JSON)' })).toBeTruthy()
  expect(screen.getByText('<demo-tag>private wording</demo-tag>')).toBeTruthy()
  expect(document.querySelector('demo-tag')).toBeNull()
  const [, request] = fetcher.mock.calls.find(([url]) => url.endsWith('/analysis/messages'))
  expect(request.headers['X-CSRF-Token']).toBe('test-token')
  expect(JSON.parse(request.body)).toEqual({ text: 'Please share your OTP', source: 'sms', languageHint: 'auto' })
})

test('scanner describes model unavailability and renders the real fallback response', async () => {
  const fallback = { ...fixture, latestAnalysis: { ...fixture.latestAnalysis,
    coverage: 'limited', modelEvidence: { status: 'unavailable', interpretation: 'Rules were available.' } } }
  visit('/scan', (url) => url.endsWith('/availability') ? reply(200, { status: 'unavailable' }) : reply(201, fallback))
  expect(await screen.findByText('Trained model unavailable. Rule and offline link checks are available.', {}, { timeout: 5000 })).toBeTruthy()
  await fill()
  expect(await screen.findByText('Rules were available.')).toBeTruthy()
  expect(screen.queryByText(/Uncalibrated spam score/)).toBeNull()
})

test.each([503, 401])('scanner renders error HTTP %s without a result', async (status) => {
  visit('/scan', (url) => url.endsWith('/availability') ? reply(200, { status: 'available' }) : reply(status, {}))
  await fill()
  expect(await screen.findByRole('alert')).toBeTruthy()
  expect(screen.queryByText('Analysis result')).toBeNull()
})

test('new account history is empty and renders the scan link', async () => {
  visit('/incidents', () => reply(200, { items: [], nextCursor: null }))
  expect(await screen.findByText(/No evidence saved yet/, {}, { timeout: 5000 })).toBeTruthy()
})

test('loads an incident detail from the history response', async () => {
  visit('/incidents', (url) => url.includes('?') ? reply(200, { items: [{ ...fixture,
    preview: 'Stored excerpt', status: 'completed', indicatorCount: 1 }], nextCursor: null }) : reply(200, fixture))
  fireEvent.click(await screen.findByRole('link', { name: 'Stored excerpt' }, { timeout: 5000 }))
  expect(await screen.findByRole('heading', { name: 'Analysis result' }, { timeout: 5000 })).toBeTruthy()
})

test('anonymous users are redirected before any private history request', async () => {
  const fetcher = visit('/incidents', () => reply(200, {}), false)
  expect(await screen.findByRole('heading', { name: 'Sign in' }, { timeout: 5000 })).toBeTruthy()
  expect(fetcher.mock.calls.some(([url]) => url.includes('/incidents'))).toBe(false)
})
