import { cleanup, fireEvent, render, screen, waitFor } from '@testing-library/react'
import { MemoryRouter, Route, Routes } from 'react-router-dom'
import { afterEach, expect, test, vi } from 'vitest'
import RiskWorkspace from './pages/RiskWorkspace.jsx'
import RiskDetailPage from './pages/RiskDetailPage.jsx'
import { protectedRequest } from './services/auth.js'

vi.mock('./services/auth.js', () => ({ protectedRequest: vi.fn() }))

const messageId = 'a'.repeat(24)
const assessmentId = 'b'.repeat(24)
const resultId = 'c'.repeat(24)
const createdAt = '2026-12-10T12:00:00Z'

function visit() {
  render(<MemoryRouter initialEntries={['/risk']}><Routes>
    <Route path="/risk" element={<RiskWorkspace />} />
    <Route path="/risk/:id" element={<h1>Saved result</h1>} />
  </Routes></MemoryRouter>)
}

afterEach(() => {
  cleanup()
  vi.resetAllMocks()
})

test('selects actual saved evidence, shows the assessed amount and submits IDs only', async () => {
  protectedRequest.mockImplementation(async (path, options) => {
    if (options?.method === 'POST') return { id: resultId }
    if (path.includes('/incidents?kind=message')) {
      return { items: [{ id: messageId, preview: 'Stored message', createdAt }] }
    }
    if (path.includes('/risk/sources/financial')) {
      return { items: [{ assessmentId, amountMinor: 50051, beneficiaryName: 'Demo Shop', destinationVersion: 2, createdAt }] }
    }
    if (path === '/risk/availability') return { video: 'unavailable' }
    return { items: [] }
  })
  visit()
  fireEvent.click(screen.getByRole('button', { name: 'New assessment' }))
  expect(screen.getByRole('button', { name: 'Review context' }).disabled).toBe(true)
  await screen.findByRole('option', { name: /Stored message/ })
  await screen.findByRole('option', { name: /Demo Shop/ })
  fireEvent.change(screen.getByLabelText('Message incident'), { target: { value: messageId } })
  fireEvent.change(screen.getByLabelText('Financial assessment'), { target: { value: assessmentId } })
  expect(screen.getByText('Video evidence unavailable')).toBeTruthy()
  fireEvent.click(screen.getByRole('button', { name: 'Review context' }))
  expect(screen.getByText(/500.51/)).toBeTruthy()
  fireEvent.click(screen.getByRole('button', { name: 'Analyze combined risk' }))
  expect(await screen.findByRole('heading', { name: 'Saved result' })).toBeTruthy()
  expect(protectedRequest).toHaveBeenCalledWith('/risk/assessments', {
    method: 'POST', payload: { financialAssessmentId: assessmentId, supportingIncidentIds: [messageId] },
    idempotencyKey: expect.any(String),
  })
})

test('retains the same request key on retry after an unavailable response', async () => {
  let submissions = 0
  protectedRequest.mockImplementation(async (path, options) => {
    if (options?.method === 'POST') {
      submissions += 1
      if (submissions === 1) throw { status: 503 }
      return { id: resultId }
    }
    if (path.includes('/incidents?kind=message')) {
      return { items: [{ id: messageId, preview: 'Stored message', createdAt }] }
    }
    if (path === '/risk/availability') return { video: 'unavailable' }
    return { items: [] }
  })
  visit()
  fireEvent.click(screen.getByRole('button', { name: 'New assessment' }))
  await screen.findByRole('option', { name: /Stored message/ })
  fireEvent.change(screen.getByLabelText('Message incident'), { target: { value: messageId } })
  fireEvent.click(screen.getByRole('button', { name: 'Review context' }))
  fireEvent.click(screen.getByRole('button', { name: 'Analyze combined risk' }))
  expect(await screen.findByRole('alert')).toBeTruthy()
  fireEvent.click(screen.getByRole('button', { name: 'Analyze combined risk' }))
  await waitFor(() => expect(submissions).toBe(2))
  const posts = protectedRequest.mock.calls.filter(([, options]) => options?.method === 'POST')
  expect(posts[0][1].idempotencyKey).toBe(posts[1][1].idempotencyKey)
})

test.each(['restricted', 'paused'])('shows the permitted simulator action for %s', async disposition => {
  const details = {
    id: resultId, subjectId: messageId, expiresAt: '2100-01-01T00:00:00Z',
    createdAt, policyVersion: 'phase8-categorical-1',
    concern: disposition === 'restricted' ? 'restricted' : 'high_concern', disposition,
    decision: {
      disposition, coverage: 'usable', independentVerification: 'required',
      appliedRules: [], contradictions: [], missingEvidence: [], recommendations: ['Verify first.'],
    },
    observations: [], sources: [], financialContext: { amountMinor: 50051, assessmentId },
  }
  protectedRequest.mockImplementation(async (path) => {
    if (path === '/simulated-transactions') return { id: 'd'.repeat(24) }
    if (path === '/risk/availability') return { gemini: 'unavailable' }
    return details
  })
  render(<MemoryRouter initialEntries={[`/risk/${resultId}`]}><Routes>
    <Route path="/risk/:id" element={<RiskDetailPage />} />
  </Routes></MemoryRouter>)
  await screen.findByRole('heading', { name: 'Combined risk findings' })
  if (disposition === 'restricted') {
    expect(screen.queryByRole('button', { name: 'Record simulated request' })).toBeNull()
    return
  }
  fireEvent.click(screen.getByRole('button', { name: 'Record simulated request' }))
  expect(await screen.findByRole('link', { name: 'View recorded simulation' })).toBeTruthy()
  expect(protectedRequest).toHaveBeenCalledWith('/simulated-transactions', {
    method: 'POST', idempotencyKey: expect.any(String),
    payload: { incidentId: messageId, assessmentId },
  })
})
