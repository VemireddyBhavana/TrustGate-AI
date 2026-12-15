import { cleanup, fireEvent, render, screen, waitFor } from '@testing-library/react'
import { MemoryRouter } from 'react-router-dom'
import { afterEach, expect, test, vi } from 'vitest'
import App from './App.jsx'

const response = (status, body) => ({
  ok: status >= 200 && status < 300, status, json: async () => body, headers: { get: () => null },
})
const source = {
  id: 'saved-message', preview: 'Saved message', createdAt: '2026-12-09T00:00:00Z',
  latestAnalysis: { amounts: [{ amountMinor: 50050 }], signals: [{ title: 'Message finding' }] },
}
const recipient = { id: 'owned-recipient', displayName: 'Example Book Shop', referenceHint: 'sim-…oks' }
const saved = {
  id: 'financial-incident',
  latestAnalysis: {
    id: 'financial-result', provisionalStatus: 'paused', coverage: 'limited',
    payment: { amountMinor: 50050, beneficiaryName: 'Example Book Shop' }, recommendations: [],
    findings: [{ code: 'amount_baseline', title: 'Insufficient payment history', status: 'insufficient_history',
      reason: 'At least five completions are needed.', evidence: { completedCount: 0 } }],
  },
}

function visit(path, route, authenticated = true) {
  vi.spyOn(document, 'cookie', 'get').mockReturnValue(authenticated ? '__Host-tg-csrf=fixture' : '')
  const fetcher = vi.fn((url, options) => Promise.resolve(url.endsWith('/users/me')
    ? response(authenticated ? 200 : 401, { displayName: 'Example Owner' })
    : route(url, options)))
  vi.stubGlobal('fetch', fetcher)
  render(<MemoryRouter initialEntries={[path]}><App /></MemoryRouter>)
  return fetcher
}

afterEach(() => { cleanup(); vi.unstubAllGlobals(); vi.restoreAllMocks() })

test.each([
  ['/beneficiaries', 'No active simulator recipients.'],
  ['/simulations', 'No simulated payment requests match this view.'],
])('renders the genuine empty response on %s', async (path, message) => {
  visit(path, () => response(200, { items: [], nextCursor: null }))
  expect(await screen.findByText(message)).toBeTruthy()
  expect(screen.getByText(/SIMULATION ONLY/)).toBeTruthy()
})

test('requires confirmation and reuses the same protected submission key', async () => {
  let requests = 0
  const fetcher = visit('/financial?incident=saved-message', (url) => {
    if (url.includes('/beneficiaries')) return response(200, { items: [recipient] })
    if (url.includes('/incidents?')) return response(200, { items: [source] })
    if (url.endsWith('/incidents/saved-message')) return response(200, source)
    if (url.endsWith('/financial/assessments')) return response(201, saved)
    requests += 1
    return response(requests === 1 ? 201 : 200, { id: 'record', state: 'paused', replayed: requests > 1 })
  })
  await screen.findByRole('option', { name: /Example Book Shop/ }, { timeout: 5000 })
  fireEvent.change(screen.getByLabelText('Beneficiary'), { target: { value: recipient.id } })
  fireEvent.click(await screen.findByRole('button', { name: 'Use extracted ₹500.50' }))
  const submit = screen.getByRole('button', { name: 'Assess payment' })
  expect(submit.disabled).toBe(true)
  fireEvent.click(screen.getByLabelText(/I confirm this amount/))
  expect(submit.disabled).toBe(false)
  fireEvent.change(screen.getByLabelText('Amount in INR'), { target: { value: '1e5' } })
  expect(submit.disabled).toBe(true)
  fireEvent.click(screen.getByRole('button', { name: 'Use extracted ₹500.50' }))
  fireEvent.click(screen.getByLabelText(/I confirm this amount/))
  fireEvent.click(submit)
  expect(await screen.findByText('Insufficient payment history')).toBeTruthy()
  const [, sent] = fetcher.mock.calls.find(([url]) => url.endsWith('/financial/assessments'))
  expect(JSON.parse(sent.body)).toMatchObject({
    amount: '500.50', beneficiaryId: recipient.id, sourceIncidentId: source.id, confirmIncidentDetails: true,
  })
  fireEvent.click(screen.getByRole('button', { name: 'Record simulated request' }))
  fireEvent.click(await screen.findByRole('button', { name: 'Retry request with same key' }))
  expect(await screen.findByText(/Existing request returned/)).toBeTruthy()
  const keys = fetcher.mock.calls.filter(([url]) => url.endsWith('/simulated-transactions'))
    .map(([, request]) => request.headers['Idempotency-Key'])
  expect(keys[0]).toBeTruthy()
  expect(keys).toEqual([keys[0], keys[0]])
})

test('a restricted result leaves out the request creation action', async () => {
  visit('/financial', (url) => url.endsWith('/financial/assessments')
    ? response(201, { ...saved, latestAnalysis: { ...saved.latestAnalysis,
      credentialRestricted: true, provisionalStatus: 'restricted' } })
    : response(200, { items: url.includes('/beneficiaries') ? [recipient] : [] }))
  await screen.findByRole('option', { name: /Example Book Shop/ })
  fireEvent.change(screen.getByLabelText('Beneficiary'), { target: { value: recipient.id } })
  fireEvent.change(screen.getByLabelText('Amount in INR'), { target: { value: '10' } })
  fireEvent.click(screen.getByRole('button', { name: 'Assess payment' }))
  expect((await screen.findByRole('alert')).textContent).toMatch(/Credential disclosure restricts/)
  expect(screen.queryByRole('button', { name: 'Record simulated request' })).toBeNull()
})

test('history shows a service error without rendering an empty success', async () => {
  visit('/simulations', (url) => url.includes('/beneficiaries')
    ? response(200, { items: [] }) : response(503, {}))
  expect((await screen.findByRole('alert')).textContent).toMatch(/could not complete/)
  expect(screen.queryByText(/No simulated payment requests/)).toBeNull()
})

test('anonymous navigation makes no protected finance request', async () => {
  const fetcher = visit('/simulations', () => response(401, {}), false)
  await screen.findByRole('heading', { name: 'Sign in' })
  await waitFor(() => {
    const urls = fetcher.mock.calls.map(([url]) => url)
    expect(urls.every((url) => url.endsWith('/users/me') || url.endsWith('/auth/firebase-config'))).toBe(true)
    expect(urls.some((url) => url.includes('/simulations') || url.includes('/beneficiaries'))).toBe(false)
  })
})
