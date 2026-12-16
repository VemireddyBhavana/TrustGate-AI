import { cleanup, fireEvent, render, screen } from '@testing-library/react'
import { MemoryRouter } from 'react-router-dom'
import { afterEach, expect, test, vi } from 'vitest'
import App from './App.jsx'

const reply = (status, body) => ({
  ok: status >= 200 && status < 300, status, json: async () => body, headers: { get: () => null },
})
const control = {
  status: 'available', maxBytes: 100_000, maxDurationSeconds: 60, transcription: { status: 'available' },
}
const saved = {
  id: 'audio-fixture', kind: 'audio', createdAt: '2026-12-09T00:00:00Z',
  latestAnalysis: {
    coverage: 'limited', metadata: { durationSeconds: 2, sampleRate: 16000, channels: 1 },
    acoustic: { rmsDbfs: -34.1, silenceRatio: 0, clippingRatio: 0, zeroCrossingRate: 0.025 },
    transcription: { status: 'available', reason: 'Fixture local inference', language: 'hi',
      languageSource: 'hint', transcript: '<demo-recording>redacted fixture</demo-recording>', segments: [] },
    syntheticVoice: { status: 'unavailable', reason: 'Detector fixture unavailable' },
    qualityFindings: [], limitations: [], textAnalysis: null,
  },
}

function visit(path, handler, owner = true) {
  vi.spyOn(document, 'cookie', 'get').mockReturnValue(owner ? '__Host-tg-csrf=fixture' : '')
  vi.stubGlobal('URL', class extends URL {
    static createObjectURL() { return 'blob:fixture' }
    static revokeObjectURL() {}
  })
  const fetcher = vi.fn((url, options) => Promise.resolve(url.endsWith('/users/me')
    ? reply(owner ? 200 : 401, { displayName: 'Fixture owner' })
    : handler(url, options)))
  vi.stubGlobal('fetch', fetcher)
  render(<MemoryRouter initialEntries={[path]}><App /></MemoryRouter>)
  return fetcher
}

afterEach(() => { cleanup(); vi.unstubAllGlobals(); vi.restoreAllMocks() })

test('checks consent, uploads multipart with CSRF and renders only returned audio evidence', async () => {
  const fetcher = visit('/audio', (url) => url.endsWith('/availability') ? reply(200, control) : reply(201, saved))
  await screen.findByText(/16-bit PCM WAV/, {}, { timeout: 5000 })
  const wav = new File(['synthetic audio fixture'], 'sample.wav', { type: 'audio/wav' })
  fireEvent.change(screen.getByLabelText('WAV recording'), { target: { files: [wav] } })
  const submit = screen.getByRole('button', { name: 'Analyze audio' })
  expect(submit.disabled).toBe(true)
  fireEvent.click(screen.getByLabelText(/I own this recording/))
  expect(submit.disabled).toBe(false)
  fireEvent.submit(submit.closest('form'))
  expect(await screen.findByText(/Language Hindi/)).toBeTruthy()
  expect(screen.getByText(/Detector fixture unavailable/)).toBeTruthy()
  expect(screen.getByRole('button', { name: 'Download analysis report (JSON)' })).toBeTruthy()
  expect(screen.getByText('Level -34.1 dBFS')).toBeTruthy()
  expect(document.querySelector('demo-recording')).toBeNull()
  const [, request] = fetcher.mock.calls.find(([url]) => url.endsWith('/analysis/audio'))
  expect(request.headers['X-CSRF-Token']).toBe('fixture')
  expect(request.headers['Content-Type']).toBeUndefined()
  expect(request.body.get('consent')).toBe('true')
})

test('records locally, converts to WAV, and uploads only after consent and submit', async () => {
  const track = { stop: vi.fn() }
  const stream = { getTracks: () => [track] }
  vi.stubGlobal('navigator', { mediaDevices: { getUserMedia: vi.fn().mockResolvedValue(stream) } })
  class TestAudioContext {
    state = 'running'
    createAnalyser() { return { fftSize: 32, getByteTimeDomainData: (data) => data.fill(128) } }
    createMediaStreamSource() { return { connect: vi.fn() } }
    async decodeAudioData() { return { duration: 1 } }
    async close() { this.state = 'closed' }
  }
  class TestOfflineAudioContext {
    destination = {}
    createBufferSource() { return { connect: vi.fn(), start: vi.fn() } }
    async startRendering() { return { getChannelData: () => new Float32Array(16_000).fill(0.25) } }
  }
  class TestMediaRecorder {
    static isTypeSupported() { return true }
    state = 'inactive'
    mimeType = 'audio/webm'
    constructor() { TestMediaRecorder.instance = this }
    start() { this.state = 'recording' }
    stop() {
      this.state = 'inactive'
      this.ondataavailable({ data: new Blob(['recording'], { type: this.mimeType }) })
      this.onstop()
    }
  }
  vi.stubGlobal('AudioContext', TestAudioContext)
  vi.stubGlobal('OfflineAudioContext', TestOfflineAudioContext)
  vi.stubGlobal('MediaRecorder', TestMediaRecorder)
  const fetcher = visit('/audio', (url) => url.endsWith('/availability') ? reply(200, control) : reply(201, saved))

  await screen.findByText(/16-bit PCM WAV/, {}, { timeout: 5000 })
  fireEvent.click(screen.getByRole('button', { name: 'Record with microphone' }))
  expect(await screen.findByText(/Recording in this browser/)).toBeTruthy()
  expect(fetcher.mock.calls.every(([url]) => !url.endsWith('/analysis/audio'))).toBe(true)

  fireEvent.click(screen.getByRole('button', { name: 'Stop recording' }))
  expect(await screen.findByLabelText('Local recording preview')).toBeTruthy()
  fireEvent.click(screen.getByLabelText(/I own this recording/))
  fireEvent.submit(screen.getByRole('button', { name: 'Analyze audio' }).closest('form'))
  expect(await screen.findByText(/Language Hindi/)).toBeTruthy()

  const [, request] = fetcher.mock.calls.find(([url]) => url.endsWith('/analysis/audio'))
  expect(request.body.get('file').name).toBe('microphone-recording.wav')
  expect(request.body.get('consent')).toBe('true')
  expect(track.stop).toHaveBeenCalled()
})

test('releases microphone access when browser audio setup fails', async () => {
  const track = { stop: vi.fn() }
  const stream = { getTracks: () => [track] }
  vi.stubGlobal('navigator', { mediaDevices: { getUserMedia: vi.fn().mockResolvedValue(stream) } })
  vi.stubGlobal('AudioContext', class { constructor() { throw new Error('audio setup failed') } })
  vi.stubGlobal('OfflineAudioContext', class {})
  vi.stubGlobal('MediaRecorder', class {})
  visit('/audio', (url) => url.endsWith('/availability') ? reply(200, control) : reply(201, saved))

  await screen.findByText(/16-bit PCM WAV/, {}, { timeout: 5000 })
  fireEvent.click(screen.getByRole('button', { name: 'Record with microphone' }))

  expect((await screen.findByRole('alert')).textContent).toMatch(/could not finish recording/)
  expect(track.stop).toHaveBeenCalled()
})

test('renders storage failure without a fabricated transcript', async () => {
  visit('/audio', (url) => url.endsWith('/availability') ? reply(200, control) : reply(503, {}))
  await screen.findByText(/16-bit PCM WAV/, {}, { timeout: 5000 })
  fireEvent.change(screen.getByLabelText('WAV recording'), {
    target: { files: [new File(['audio'], 'sample.wav', { type: 'audio/wav' })] },
  })
  fireEvent.click(screen.getByLabelText(/I own this recording/))
  fireEvent.submit(screen.getByRole('button', { name: 'Analyze audio' }).closest('form'))
  expect((await screen.findByRole('alert')).textContent).toMatch(/unavailable/)
  expect(screen.queryByText('Speech transcript')).toBeNull()
})

test('history links load authorized audio analysis using the existing incident detail route', async () => {
  visit('/incidents', (url) => url.includes('?') ? reply(200, { items: [{
    id: saved.id, kind: 'audio', source: 'audio', preview: 'Saved audio fixture',
    createdAt: saved.createdAt, status: 'completed', indicatorCount: 0,
  }] }) : reply(200, saved))
  fireEvent.click(await screen.findByRole('link', { name: 'Saved audio fixture' }, { timeout: 5000 }))
  expect(await screen.findByRole('heading', { name: 'Audio analysis result' })).toBeTruthy()
  expect(screen.getByRole('link', { name: /Assess a simulated payment for this recording/ })).toBeTruthy()
})

test('anonymous visitors cannot request audio availability or upload', async () => {
  const fetcher = visit('/audio', () => reply(403, {}), false)
  await screen.findByRole('heading', { name: 'Sign in' })
  const urls = fetcher.mock.calls.map(([url]) => url)
  expect(urls.every((url) => url.endsWith('/users/me') || url.endsWith('/auth/firebase-config'))).toBe(true)
  expect(urls.some((url) => url.includes('/analysis/audio'))).toBe(false)
})

test('refreshes an expired access session before uploading multipart audio', async () => {
  vi.spyOn(document, 'cookie', 'get').mockReturnValue('__Host-tg-csrf=fixture')
  vi.stubGlobal('URL', class extends URL {
    static createObjectURL() { return 'blob:fixture' }
    static revokeObjectURL() {}
  })
  let meCalls = 0
  const fetcher = vi.fn((url) => {
    if (url.endsWith('/users/me')) {
      meCalls += 1
      return Promise.resolve(meCalls === 1 ? reply(200, { displayName: 'Fixture owner' }) : reply(401, {}))
    }
    if (url.endsWith('/auth/refresh')) return Promise.resolve(reply(200, { profile: { displayName: 'Fixture owner' } }))
    if (url.endsWith('/availability')) return Promise.resolve(reply(200, control))
    if (url.endsWith('/analysis/audio')) return Promise.resolve(reply(201, saved))
    return Promise.resolve(reply(404, {}))
  })
  vi.stubGlobal('fetch', fetcher)
  render(<MemoryRouter initialEntries={['/audio']}><App /></MemoryRouter>)

  await screen.findByText(/16-bit PCM WAV/, {}, { timeout: 5000 })
  fireEvent.change(screen.getByLabelText('WAV recording'), {
    target: { files: [new File(['audio'], 'sample.wav', { type: 'audio/wav' })] },
  })
  fireEvent.click(screen.getByLabelText(/I own this recording/))
  fireEvent.submit(screen.getByRole('button', { name: 'Analyze audio' }).closest('form'))

  expect(await screen.findByText(/Language Hindi/, {}, { timeout: 5000 })).toBeTruthy()
  const urls = fetcher.mock.calls.map(([url]) => url)
  const refreshIdx = urls.findIndex((url) => url.endsWith('/auth/refresh'))
  const uploadIdx = urls.findIndex((url) => url.endsWith('/analysis/audio'))
  expect(refreshIdx).toBeGreaterThan(-1)
  expect(refreshIdx).toBeLessThan(uploadIdx)
})
