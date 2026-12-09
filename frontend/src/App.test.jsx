import { cleanup, fireEvent, render, screen, waitFor } from '@testing-library/react'
import { MemoryRouter } from 'react-router-dom'
import { afterEach, expect, test, vi } from 'vitest'
import App from './App.jsx'

const healthy = { status: 'ok', service: 'trustgate-ai-api' }
const ready = { status: 'ready', database: 'available' }
const unavailable = { status: 'unavailable', database: 'unavailable' }
const reply = (status, body) => ({ status, json: async () => body })

function showApp() {
  render(<MemoryRouter><App /></MemoryRouter>)
}

afterEach(() => {
  cleanup()
  vi.unstubAllGlobals()
})

test('renders the prototype and displays loading while the API request is pending', () => {
  vi.stubGlobal('fetch', vi.fn(() => new Promise(() => {})))
  showApp()
  expect(screen.getByRole('heading', { name: 'Stop Fraud Before Money Is Transferred.' })).toBeTruthy()
  expect(screen.getByText('Development prototype')).toBeTruthy()
  expect(screen.getByRole('status').textContent).toContain('Checking')
  expect(screen.getByRole('button', { name: 'Check again' }).disabled).toBe(true)
})

test('shows the API and database success returned in their responses', async () => {
  vi.stubGlobal('fetch', vi.fn().mockResolvedValueOnce(reply(200, healthy)).mockResolvedValueOnce(reply(200, ready)))
  showApp()
  expect(await screen.findByText('Ready', { exact: true })).toBeTruthy()
  expect(screen.getByText('Online', { exact: true })).toBeTruthy()
})

test('distinguishes reachable API from unavailable database', async () => {
  vi.stubGlobal('fetch', vi.fn().mockResolvedValueOnce(reply(200, healthy)).mockResolvedValueOnce(reply(503, unavailable)))
  showApp()
  expect(await screen.findByText('Unavailable', { exact: true })).toBeTruthy()
  expect(screen.getByText('Online', { exact: true })).toBeTruthy()
})

test('shows API failure and allows a retry that checks both services', async () => {
  const fetch = vi.fn().mockRejectedValueOnce(new TypeError('offline'))
    .mockResolvedValueOnce(reply(200, healthy)).mockResolvedValueOnce(reply(200, ready))
  vi.stubGlobal('fetch', fetch)
  showApp()
  expect(await screen.findByText('Unavailable', { exact: true })).toBeTruthy()
  expect(screen.getByText('Not checked', { exact: true })).toBeTruthy()
  fireEvent.click(screen.getByRole('button', { name: 'Check again' }))
  expect(await screen.findByText('Ready', { exact: true })).toBeTruthy()
  expect(fetch.mock.calls.map(([url]) => url)).toEqual(['/api/v1/health', '/api/v1/health', '/api/v1/ready'])
})

test('shows timeout and leaves the retry control available', async () => {
  vi.stubGlobal('fetch', vi.fn().mockRejectedValue(new DOMException('Timeout', 'TimeoutError')))
  showApp()
  expect(await screen.findByText('Timed out', { exact: true })).toBeTruthy()
  await waitFor(() => expect(screen.getByRole('button', { name: 'Check again' }).disabled).toBe(false))
})

test('reports an unexpected response without marking the database ready', async () => {
  vi.stubGlobal('fetch', vi.fn().mockResolvedValueOnce(reply(200, healthy)).mockResolvedValueOnce(reply(200, { status: 'ok' })))
  showApp()
  expect(await screen.findByText('Unknown', { exact: true })).toBeTruthy()
  expect(screen.queryByText('Ready', { exact: true })).toBeNull()
})
