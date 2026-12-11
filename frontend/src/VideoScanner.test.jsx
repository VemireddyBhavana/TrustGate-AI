import { cleanup, fireEvent, render, screen } from '@testing-library/react'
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
      speechAnalysis: 'unavailable',
      visualModel: 'unavailable',
    }))
    return Promise.resolve(reply(503, {}))
  }))

  vi.spyOn(document, 'cookie', 'get').mockReturnValue('__Host-tg-csrf=test-token')
  render(<MemoryRouter initialEntries={['/video']}><App /></MemoryRouter>)

  expect(await screen.findByRole('heading', { name: 'Analyze a video' })).toBeTruthy()
  expect(await screen.findByText('Video analysis is disabled in this local configuration.')).toBeTruthy()
  expect(screen.getByRole('checkbox', { name: /permission to submit and analyze this recording/i })).toBeTruthy()
  expect(screen.getByRole('button', { name: 'Analyze video' }).disabled).toBe(true)
})

test('video submission polls the durable job and persists the result through owner review', async () => {
  const incident = {
    id: '65aa4d4f4f4f4f4f4f4f4f4f',
    kind: 'video',
    preview: 'Video: 1 seconds',
    createdAt: '2026-12-11T10:00:00Z',
    latestAnalysis: {
      metadata: { durationSeconds: 1, resolution: '320x240', frameRate: 5, videoCodec: 'h264', containerFormat: 'mp4' },
      frameSampling: { extractedCount: 1, requestedCount: 4 },
      faceDetection: { detectedFaceCount: 0, framesContainingFaces: 0, faceCoverageRatio: 0, limitations: [] },
      videoQuality: { blurScore: null, brightness: null },
      visualAnalysis: { status: 'unavailable', message: null },
      audio: { extractionStatus: 'no_audio_track', analysis: { status: 'no_audio_track' } },
      securityFindings: { scamIndicators: [], credentialDisclosure: false },
      limitations: [],
      recommendedSafetyActions: [],
    },
  }
  const fetch = vi.fn((url, options = {}) => {
    if (url.endsWith('/users/me')) return Promise.resolve(reply(200, { displayName: 'Fixture owner' }))
    if (url.endsWith('/analysis/video/availability')) return Promise.resolve(reply(200, {
      status: 'available', worker: 'available', metadata: 'available', frameExtraction: 'available',
      faceDetection: 'haar_fallback_available', audioExtraction: 'available',
      speechAnalysis: 'unavailable', visualModel: 'unavailable',
    }))
    if (url.endsWith('/analysis/video') && options.method === 'POST') {
      return Promise.resolve(reply(202, { jobId: '65aa4d4f4f4f4f4f4f4f4f4f', status: 'queued' }))
    }
    if (url.endsWith('/analysis/video/jobs/65aa4d4f4f4f4f4f4f4f4f4f/complete')) {
      return Promise.resolve(reply(200, incident))
    }
    if (url.endsWith('/analysis/video/jobs/65aa4d4f4f4f4f4f4f4f4f4f')) {
      return Promise.resolve(reply(200, { jobId: '65aa4d4f4f4f4f4f4f4f4f4f', status: 'ready' }))
    }
    return Promise.resolve(reply(503, {}))
  })
  vi.stubGlobal('fetch', fetch)
  vi.spyOn(document, 'cookie', 'get').mockReturnValue('__Host-tg-csrf=test-token')
  render(<MemoryRouter initialEntries={['/video']}><App /></MemoryRouter>)

  const file = new File([new Uint8Array([0, 1, 2])], 'sample.mp4', { type: 'video/mp4' })
  fireEvent.change(await screen.findByLabelText('Video file'), { target: { files: [file] } })
  fireEvent.click(screen.getByRole('checkbox', { name: /permission to submit and analyze this recording/i }))
  fireEvent.click(screen.getByRole('button', { name: 'Analyze video' }))

  expect(await screen.findByRole('heading', { name: 'Video analysis result' })).toBeTruthy()
  expect(fetch.mock.calls.some(([url]) => url.endsWith('/analysis/video/jobs/65aa4d4f4f4f4f4f4f4f4f4f'))).toBe(true)
  expect(fetch.mock.calls.some(([url, options]) => url.endsWith('/complete') && options.method === 'POST')).toBe(true)
})


test('queued video jobs can be cancelled from the status view', async () => {
  let cancelled = false
  const jobId = '65aa4d4f4f4f4f4f4f4f4f4f'
  const fetch = vi.fn((url, options = {}) => {
    if (url.endsWith('/users/me')) return Promise.resolve(reply(200, { displayName: 'Fixture owner' }))
    if (url.endsWith('/analysis/video/availability')) return Promise.resolve(reply(200, {
      status: 'available', worker: 'available', metadata: 'available', frameExtraction: 'available',
      faceDetection: 'haar_fallback_available', audioExtraction: 'available',
      speechAnalysis: 'unavailable', visualModel: 'unavailable',
    }))
    if (url.endsWith('/analysis/video') && options.method === 'POST') {
      return Promise.resolve(reply(202, { jobId, status: 'queued' }))
    }
    if (url.endsWith('/analysis/video/jobs/' + jobId + '/cancel') && options.method === 'POST') {
      cancelled = true
      return Promise.resolve(reply(200, { jobId, status: 'cancelled' }))
    }
    if (url.endsWith('/analysis/video/jobs/' + jobId)) {
      return Promise.resolve(reply(200, { jobId, status: cancelled ? 'cancelled' : 'queued' }))
    }
    return Promise.resolve(reply(503, {}))
  })
  vi.stubGlobal('fetch', fetch)
  vi.spyOn(document, 'cookie', 'get').mockReturnValue('__Host-tg-csrf=test-token')
  render(<MemoryRouter initialEntries={['/video']}><App /></MemoryRouter>)

  const file = new File([new Uint8Array([0, 1, 2])], 'sample.mp4', { type: 'video/mp4' })
  fireEvent.change(await screen.findByLabelText('Video file'), { target: { files: [file] } })
  fireEvent.click(screen.getByRole('checkbox', { name: /permission to submit and analyze this recording/i }))
  fireEvent.click(screen.getByRole('button', { name: 'Analyze video' }))
  fireEvent.click(await screen.findByRole('button', { name: 'Cancel queued analysis' }))

  expect(await screen.findByText('Queued video analysis was cancelled.')).toBeTruthy()
  expect(fetch.mock.calls.some(([url, options]) => url.endsWith('/cancel') && options.method === 'POST')).toBe(true)
})
