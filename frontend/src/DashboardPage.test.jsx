import { cleanup, render, screen, within } from '@testing-library/react'
import { MemoryRouter } from 'react-router-dom'
import { afterEach, expect, test, vi } from 'vitest'
import App from './App.jsx'

const profile = { id: 'owner-fixture', displayName: 'Demo Owner', email: 'owner@example.com' }
const response = (status, body) => ({
  ok: status >= 200 && status < 300,
  status,
  json: async () => body,
  headers: { get: () => null },
})
const snapshot = {
  summary: {
    totalAnalyses: 17,
    messages: 8,
    audio: 3,
    financial: 6,
    suspiciousIncidents: 4,
    beneficiaries: 2,
    simulatedPayments: 5,
    pendingReviews: 1,
  },
  timeline: [],
  indicatorCategories: [{ key: 'urgency', count: 4 }],
  paymentStates: [{ key: 'paused', count: 1 }],
  verificationSummary: {
    activeContacts: 2,
    pending: 3,
    confirmed: 1,
    denied: 2,
    expired: 4,
    revoked: 0,
  },
  recentIncidents: [{
    id: 'saved-incident',
    analysisId: 'saved-analysis',
    kind: 'message',
    label: 'Stored message finding',
    createdAt: '2026-12-09T12:00:00Z',
    indicatorCount: 1,
    requiresReview: true,
  }],
  activity: [{
    id: 'saved-audit-event',
    event: 'message_analyzed',
    createdAt: '2026-12-09T12:00:00Z',
  }],
}

function visit(dashboardResponse) {
  vi.spyOn(document, 'cookie', 'get').mockReturnValue('__Host-tg-csrf=fixture')
  const fetcher = vi.fn(async (url) => {
    if (url.endsWith('/users/me')) return response(200, profile)
    if (url.endsWith('/dashboard')) return dashboardResponse
    throw new Error(`Unexpected request: ${url}`)
  })
  vi.stubGlobal('fetch', fetcher)
  render(<MemoryRouter initialEntries={['/dashboard']}><App /></MemoryRouter>)
  return fetcher
}

afterEach(() => {
  cleanup()
  vi.unstubAllGlobals()
  vi.restoreAllMocks()
})

test('renders dashboard totals and recent incidents from the API response', async () => {
  const fetcher = visit(response(200, snapshot))
  expect(await screen.findByText('Stored message finding', {}, { timeout: 5000 })).toBeTruthy()
  const statistics = within(screen.getByLabelText('Workspace statistics'))
  expect(statistics.getByText('17', { exact: true })).toBeTruthy()
  expect(statistics.getByText('8', { exact: true })).toBeTruthy()
  expect(statistics.getByText('4', { exact: true })).toBeTruthy()
  const verification = screen.getByRole('heading', { name: 'Trusted-contact verification' }).closest('section')
  expect(within(verification).getByText('Active contacts').parentElement.querySelector('dd').textContent).toBe('2')
  expect(within(verification).getByText('Waiting for response').parentElement.querySelector('dd').textContent).toBe('3')
  expect(fetcher.mock.calls.some(([url]) => url.endsWith('/dashboard'))).toBe(true)
})

test('reports dashboard failure instead of presenting invented zero counts', async () => {
  visit(response(503, { error: { code: 'database_unavailable' } }))
  expect(await screen.findByRole('alert')).toBeTruthy()
  expect(screen.queryByRole('definition')).toBeNull()
  expect(screen.queryByText('No incidents yet')).toBeNull()
})

test('shows combined assessment counts and categories from the dashboard response', async () => {
  visit(response(200, { ...snapshot, risk: {
    totalAssessments: 3, requiresReview: 2, restrictedSimulationAttempts: 1,
    evidenceModalities: ['message', 'audio'],
    concerns: [{ key: 'restricted', count: 2 }],
    recent: [{ id: 'a'.repeat(24), concern: 'restricted', createdAt: '2026-12-10T12:00:00Z' }],
  } }))
  expect(await screen.findByRole('heading', { name: 'Combined risk assessments' }, { timeout: 5000 })).toBeTruthy()
  expect(screen.getByText('Saved evidence types: Message, Audio')).toBeTruthy()
  expect(screen.getByRole('link', { name: /Restricted/ }).getAttribute('href')).toBe(`/risk/${'a'.repeat(24)}`)
})
