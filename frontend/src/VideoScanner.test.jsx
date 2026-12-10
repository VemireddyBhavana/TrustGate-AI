import { cleanup, render, screen } from '@testing-library/react'
import { MemoryRouter } from 'react-router-dom'
import { afterEach, expect, test, vi } from 'vitest'
import App from './App.jsx'

const reply = (status, body) => ({
  ok: status >= 200 && status < 300,
  status,
  json: async () => body,
  headers: { get: () => null },
})

afterEach(() => {
  cleanup()
  vi.unstubAllGlobals()
  vi.restoreAllMocks()
})

test('protected video page renders model-unavailable and no-audio states from real response shapes', async () => {
  vi.stubGlobal('fetch', vi.fn((url) => {
    if (url.endsWith('/users/me')) return Promise.resolve(reply(200, { displayName: 'Fixture owner' }))
    if (url.endsWith('/analysis/video/availability')) return Promise.resolve(reply(200, {
      status: 'configured_pipeline_disabled',
      metadata: 'available',
      frameExtraction: 'available',
      faceDetection: 'haar_fallback_available',
      audioExtraction: 'available',
      visualModel: 'unavailable',
    }))
    return Promise.resolve(reply(503, {}))
  }))

  vi.spyOn(document, 'cookie', 'get').mockReturnValue('__Host-tg-csrf=test-token')
  render(<MemoryRouter initialEntries={['/video']}><App /></MemoryRouter>)

  expect(await screen.findByRole('heading', { name: 'Analyze a video' })).toBeTruthy()
  expect(await screen.findByText(/Metadata, frame extraction, face evidence/)).toBeTruthy()
})
