import { cleanup, fireEvent, render, screen, waitFor } from '@testing-library/react'
import { MemoryRouter } from 'react-router-dom'
import { afterEach, expect, test, vi } from 'vitest'
import App from './App.jsx'

const healthy = { status: 'ok', service: 'trustgate-ai-api' }
const ready = { status: 'ready', database: 'available' }
const unavailable = { status: 'unavailable', database: 'unavailable' }
const reply = (status, body) => ({
  ok: status >= 200 && status < 300,
  status,
  json: async () => body,
})

function showApp(path = '/') {
  render(<MemoryRouter initialEntries={[path]}><App /></MemoryRouter>)
}

function statusFetcher(health, readiness) {
  return vi.fn(async (url) => {
    if (url.endsWith('/users/me')) return reply(401, {})
    if (url.endsWith('/health')) return health()
    if (url.endsWith('/ready')) return readiness()
    throw new Error(`Unexpected request: ${url}`)
  })
}

afterEach(() => {
  cleanup()
  vi.unstubAllGlobals()
})

test('renders the product landing page without claiming live service data', () => {
  const fetcher = vi.fn()
  vi.stubGlobal('fetch', fetcher)
  showApp()
  expect(screen.getByRole('heading', { name: 'Pause and verify before you act.' })).toBeTruthy()
  expect(screen.getAllByRole('link', { name: 'Get started' })).toHaveLength(3)
  expect(fetcher).not.toHaveBeenCalled()
})

test('provides public terms that describe simulated payments and analysis limits', () => {
  vi.stubGlobal('fetch', vi.fn())
  showApp('/terms')
  expect(screen.getByRole('heading', { name: 'Terms and limitations' })).toBeTruthy()
  expect(screen.getByText(/does not connect to bank, UPI, card, or payment rails/i)).toBeTruthy()
  expect(screen.getByText(/A low-risk result does not establish that a request is safe/i)).toBeTruthy()
})

test('shows live API and database status returned by their endpoints', async () => {
  vi.stubGlobal('fetch', statusFetcher(
    () => Promise.resolve(reply(200, healthy)),
    () => Promise.resolve(reply(200, ready)),
  ))
  showApp('/status')
  expect(await screen.findByText('Available', { exact: true })).toBeTruthy()
  expect(screen.getByText('Online', { exact: true })).toBeTruthy()
})

test('distinguishes a reachable API from an unavailable database', async () => {
  vi.stubGlobal('fetch', statusFetcher(
    () => Promise.resolve(reply(200, healthy)),
    () => Promise.resolve(reply(503, unavailable)),
  ))
  showApp('/status')
  expect(await screen.findByText('Unavailable', { exact: true })).toBeTruthy()
  expect(screen.getByText('Online', { exact: true })).toBeTruthy()
})

test('shows API failure and retries both health checks', async () => {
  let healthAttempts = 0
  const fetcher = statusFetcher(
    () => {
      healthAttempts += 1
      return healthAttempts === 1
        ? Promise.reject(new TypeError('offline'))
        : Promise.resolve(reply(200, healthy))
    },
    () => Promise.resolve(reply(200, ready)),
  )
  vi.stubGlobal('fetch', fetcher)
  showApp('/status')
  expect(await screen.findByText('Unavailable', { exact: true })).toBeTruthy()
  expect(screen.getByText('Waiting', { exact: true })).toBeTruthy()
  fireEvent.click(screen.getByRole('button', { name: 'Check again' }))
  expect(await screen.findByText('Available', { exact: true })).toBeTruthy()
  expect(fetcher.mock.calls
    .map(([url]) => url)
    .filter((url) => url.endsWith('/health') || url.endsWith('/ready')))
    .toEqual(['/api/v1/health', '/api/v1/health', '/api/v1/ready'])
})

test('shows timeout while keeping service checks retryable', async () => {
  vi.stubGlobal('fetch', statusFetcher(
    () => Promise.reject(new DOMException('Timeout', 'TimeoutError')),
    () => Promise.resolve(reply(200, ready)),
  ))
  showApp('/status')
  expect(await screen.findByText('Timed out', { exact: true })).toBeTruthy()
  await waitFor(() => expect(screen.getByRole('button', { name: 'Check again' }).disabled).toBe(false))
})

test('does not mark MongoDB ready on an unexpected readiness response', async () => {
  vi.stubGlobal('fetch', statusFetcher(
    () => Promise.resolve(reply(200, healthy)),
    () => Promise.resolve(reply(200, { status: 'ok' })),
  ))
  showApp('/status')
  expect(await screen.findByText('Unknown', { exact: true })).toBeTruthy()
  expect(screen.queryByText('Available', { exact: true })).toBeNull()
})
