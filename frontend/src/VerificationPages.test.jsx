import { cleanup, fireEvent, render, screen, waitFor } from '@testing-library/react'
import { StrictMode } from 'react'
import { MemoryRouter, Route, Routes } from 'react-router-dom'
import { afterEach, expect, test, vi } from 'vitest'
import { ContactReviewPage, VerificationTimelinePage } from './pages/VerificationPages.jsx'
import { protectedRequest } from './services/auth.js'

vi.mock('./services/auth.js', () => ({ protectedRequest: vi.fn() }))

const response = (status, body) => ({
  ok: status >= 200 && status < 300,
  status,
  json: async () => body,
})

afterEach(() => {
  cleanup()
  vi.resetAllMocks()
  vi.unstubAllGlobals()
  vi.restoreAllMocks()
})

test('clears the capability fragment, requires explicit consent, and cannot complete a simulation', async () => {
  const capability = 'A'.repeat(43)
  window.history.replaceState({}, '', `/contact-review/request-fixture#${capability}`)
  const fetcher = vi.fn(async (url) => {
    if (url.endsWith('/public/verification/preview')) {
      return response(200, {
        purpose: 'incident',
        contactName: 'Synthetic Contact',
        currency: 'INR',
        amountMinor: 12500,
        beneficiaryName: 'Demo Recipient',
        method: 'simulated_transfer',
        purposeLabel: 'Family support',
        expiresAt: '2026-12-11T12:00:00Z',
        identityAssurance: 'synthetic_only',
      })
    }
    if (url.endsWith('/public/verification/incident-response')) return response(204, null)
    throw new Error(`Unexpected request: ${url}`)
  })
  vi.stubGlobal('fetch', fetcher)

  render(
    <StrictMode>
      <MemoryRouter initialEntries={['/contact-review/request-fixture']}>
        <Routes>
          <Route path="/contact-review/:id" element={<ContactReviewPage />} />
        </Routes>
      </MemoryRouter>
    </StrictMode>,
  )

  expect(await screen.findByRole('heading', { name: 'Review one simulated request' })).toBeTruthy()
  expect(screen.getByText(/synthetic inbox proves no real identity/)).toBeTruthy()
  expect(window.location.hash).toBe('')
  const confirm = screen.getByRole('button', { name: 'Confirm this request' })
  expect(confirm.disabled).toBe(true)
  fireEvent.click(screen.getByRole('checkbox'))
  expect(confirm.disabled).toBe(false)
  fireEvent.click(confirm)
  expect(await screen.findByText(/owner must still make a separate review decision/)).toBeTruthy()

  const previewCall = fetcher.mock.calls.find(([url]) => url.endsWith('/public/verification/preview'))
  expect(previewCall[1].credentials).toBe('omit')
  expect(JSON.parse(previewCall[1].body)).toEqual({
    requestId: 'request-fixture',
    token: capability,
  })
  const responseCall = fetcher.mock.calls.find(([url]) => url.endsWith('/public/verification/incident-response'))
  expect(responseCall[1].credentials).toBe('omit')
  expect(JSON.parse(responseCall[1].body)).toEqual({
    requestId: 'request-fixture',
    token: capability,
    decision: 'confirm',
  })
  await waitFor(() => expect(fetcher).toHaveBeenCalledTimes(2))
  expect(fetcher.mock.calls.filter(([url]) => url.endsWith('/public/verification/preview'))).toHaveLength(1)
})

test('shows only persisted verification events and links to the saved report', async () => {
  const id = 'a'.repeat(24)
  protectedRequest.mockResolvedValue({
    id,
    purpose: 'incident',
    status: 'confirmed',
    transactionId: 'b'.repeat(24),
    timeline: [{
      id: 'c'.repeat(24),
      event: 'verification_confirmed',
      actor: 'contact',
      outcome: 'success',
      reasonCode: 'contact_confirmed',
      createdAt: '2026-12-10T00:01:00Z',
    }],
  })

  render(
    <MemoryRouter initialEntries={[`/verifications/${id}`]}>
      <Routes>
        <Route path="/verifications/:id" element={<VerificationTimelinePage />} />
      </Routes>
    </MemoryRouter>,
  )

  expect(await screen.findByRole('heading', { name: 'Verification event timeline' })).toBeTruthy()
  expect(screen.getByText('Contact response recorded')).toBeTruthy()
  expect(screen.getByText('contact · success · contact_confirmed')).toBeTruthy()
  expect(screen.getByRole('link', { name: /professional report/ }).getAttribute('href'))
    .toBe(`/verifications/${id}/report`)
  expect(protectedRequest).toHaveBeenCalledWith(`/verifications/${id}`)
})
