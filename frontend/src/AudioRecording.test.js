import { afterEach, expect, test, vi } from 'vitest'
import { convertRecordingToWav, encodePcm16Wav } from './services/audioRecording.js'

afterEach(() => vi.unstubAllGlobals())

test('encodes a bounded mono PCM16 WAV with correct signed samples', async () => {
  const wav = encodePcm16Wav(new Float32Array([-1, 0, 1]))
  const bytes = new DataView(await wav.arrayBuffer())

  expect(wav.type).toBe('audio/wav')
  expect(bytes.getUint32(4, true)).toBe(42)
  expect(bytes.getUint16(20, true)).toBe(1)
  expect(bytes.getUint16(22, true)).toBe(1)
  expect(bytes.getUint32(24, true)).toBe(16_000)
  expect(bytes.getUint16(34, true)).toBe(16)
  expect(bytes.getInt16(44, true)).toBe(-32_768)
  expect(bytes.getInt16(46, true)).toBe(0)
  expect(bytes.getInt16(48, true)).toBe(32_767)
})

test('resamples a permitted recording and rejects one beyond the configured duration', async () => {
  let decodedDuration = 1
  let renderArguments
  class TestAudioContext {
    state = 'running'
    async decodeAudioData() { return { duration: decodedDuration } }
    async close() { this.state = 'closed' }
  }
  class TestOfflineAudioContext {
    constructor(...args) { renderArguments = args; this.destination = {} }
    createBufferSource() { return { connect: vi.fn(), start: vi.fn() } }
    async startRendering() { return { getChannelData: () => new Float32Array(16_000) } }
  }
  vi.stubGlobal('AudioContext', TestAudioContext)
  vi.stubGlobal('OfflineAudioContext', TestOfflineAudioContext)

  const wav = await convertRecordingToWav(new Blob(['recording']), 60)
  expect(renderArguments).toEqual([1, 16_000, 16_000])
  expect(wav.size).toBe(32_044)

  decodedDuration = 61
  await expect(convertRecordingToWav(new Blob(['recording']), 60)).rejects.toThrow('recording_too_long')
})
