import { cleanup, fireEvent, render, screen } from '@testing-library/react'
import { MemoryRouter } from 'react-router-dom'
import { afterEach, expect, test, vi } from 'vitest'
import { protectedRequest } from './services/auth.js'
import usePrivateRead from './hooks/usePrivateRead.js'
import SecurityAssistantPage from './pages/SecurityAssistantPage.jsx'

vi.mock('./services/auth.js', () => ({ protectedRequest: vi.fn() }))
vi.mock('./hooks/usePrivateRead.js', () => ({ default: vi.fn() }))

afterEach(() => {
  cleanup()
  vi.clearAllMocks()
})

test('allows a local request without consent and labels the provider fallback', async () => {
  usePrivateRead.mockReturnValue({
    data: {
      recentIncidents: [{
        id: 'owned-incident',
        kind: 'message',
        createdAt: '2026-12-09T12:00:00Z',
      }],
    },
    loading: false,
    error: null,
  })
  protectedRequest.mockResolvedValue({
    incidentId: 'owned-incident',
    mode: 'rule_fallback',
    summary: 'Saved finding summary',
    explanation: 'A local explanation based on stored rules.',
    nextSteps: ['Verify using a trusted channel.'],
    ruleRecommendations: ['Do not share credentials.'],
    limitations: ['Model unavailable.'],
    financialAuthority: 'none',
    paymentSimulationOnly: true,
  })
  render(<MemoryRouter><SecurityAssistantPage /></MemoryRouter>)

  const consent = screen.getByRole('checkbox', {
    name: /consent to sending minimized saved findings/i,
  })
  expect(consent.checked).toBe(false)
  expect(consent.required).toBe(false)
  fireEvent.change(screen.getByLabelText(/Saved analysis/), { target: { value: 'owned-incident' } })
  fireEvent.click(consent)
  fireEvent.click(screen.getByRole('button', { name: 'Send question' }))

  expect(await screen.findByText('Saved finding summary')).toBeTruthy()
  expect(screen.getByText('Local rule-based explanation · Gemini is unavailable')).toBeTruthy()
  expect(protectedRequest).toHaveBeenCalledWith('/ai/explanations', {
    method: 'POST',
    payload: { incidentId: 'owned-incident', consent: true, question: null, language: 'en' },
    timeout: 35_000,
  })
})

test('can ask a suggested question without a saved analysis or external consent', async () => {
  usePrivateRead.mockReturnValue({ data: { recentIncidents: [] }, loading: false })
  protectedRequest.mockResolvedValue({
    kind: 'general', mode: 'local_only', summary: 'General security guidance.',
    explanation: 'Keep codes private.', nextSteps: ['Verify independently.'], limitations: [],
  })
  render(<MemoryRouter><SecurityAssistantPage /></MemoryRouter>)
  fireEvent.click(screen.getByRole('button', { name: /requests an OTP/ }))
  fireEvent.click(screen.getByRole('button', { name: 'Send question' }))
  expect(await screen.findByText('Keep codes private.')).toBeTruthy()
  expect(protectedRequest.mock.calls[0][1].payload).toMatchObject({ incidentId: null, consent: false })
})
