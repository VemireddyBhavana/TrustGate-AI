const TARGET_SAMPLE_RATE = 16_000

export function encodePcm16Wav(samples, sampleRate = TARGET_SAMPLE_RATE) {
  const dataLength = samples.length * 2
  const buffer = new ArrayBuffer(44 + dataLength)
  const view = new DataView(buffer)
  const writeText = (offset, value) => {
    for (let index = 0; index < value.length; index += 1) {
      view.setUint8(offset + index, value.charCodeAt(index))
    }
  }

  writeText(0, 'RIFF')
  view.setUint32(4, 36 + dataLength, true)
  writeText(8, 'WAVE')
  writeText(12, 'fmt ')
  view.setUint32(16, 16, true)
  view.setUint16(20, 1, true)
  view.setUint16(22, 1, true)
  view.setUint32(24, sampleRate, true)
  view.setUint32(28, sampleRate * 2, true)
  view.setUint16(32, 2, true)
  view.setUint16(34, 16, true)
  writeText(36, 'data')
  view.setUint32(40, dataLength, true)

  for (let index = 0; index < samples.length; index += 1) {
    const sample = Math.max(-1, Math.min(1, samples[index]))
    view.setInt16(44 + index * 2, Math.round(sample < 0 ? sample * 0x8000 : sample * 0x7fff), true)
  }

  return new Blob([buffer], { type: 'audio/wav' })
}

export async function convertRecordingToWav(recording, maxDurationSeconds) {
  if (!recording.size) throw new Error('recording_empty')

  const AudioContextConstructor = window.AudioContext ?? window.webkitAudioContext
  const OfflineAudioContextConstructor = window.OfflineAudioContext ?? window.webkitOfflineAudioContext
  if (!AudioContextConstructor || !OfflineAudioContextConstructor) {
    throw new Error('recording_unsupported')
  }

  const decoder = new AudioContextConstructor()
  try {
    const decoded = await decoder.decodeAudioData(await recording.arrayBuffer())
    if (decoded.duration > maxDurationSeconds) throw new Error('recording_too_long')

    const outputLength = Math.ceil(decoded.duration * TARGET_SAMPLE_RATE)
    if (!outputLength) throw new Error('recording_empty')
    const renderer = new OfflineAudioContextConstructor(1, outputLength, TARGET_SAMPLE_RATE)
    const source = renderer.createBufferSource()
    source.buffer = decoded
    source.connect(renderer.destination)
    source.start(0)
    return encodePcm16Wav((await renderer.startRendering()).getChannelData(0))
  } finally {
    if (decoder.state !== 'closed') await decoder.close()
  }
}
export async function readWavPreview(file) {
  const data = new DataView(await file.arrayBuffer())
  const chunkId = (offset) => data.getUint32(offset)
  if (data.byteLength < 44 || chunkId(0) !== 0x52494646 || chunkId(8) !== 0x57415645) return null

  let format
  let audio
  for (let offset = 12; offset + 8 <= data.byteLength;) {
    const size = data.getUint32(offset + 4, true)
    const start = offset + 8
    if (start + size > data.byteLength) return null
    if (chunkId(offset) === 0x666d7420 && size >= 16) {
      format = {
        encoding: data.getUint16(start, true),
        channels: data.getUint16(start + 2, true),
        sampleRate: data.getUint32(start + 4, true),
        bits: data.getUint16(start + 14, true),
      }
    }
    if (chunkId(offset) === 0x64617461 && !audio) audio = { start, size }
    if (format && audio) break
    offset = start + size + (size % 2)
  }

  if (!audio || format?.encoding !== 1 || format.bits !== 16 ||
      ![1, 2].includes(format.channels) || !format.sampleRate) return null
  const frames = Math.floor(audio.size / (format.channels * 2))
  if (!frames) return null
  const bars = Array.from({ length: Math.min(64, frames) }, () => 0)
  const stride = Math.max(1, Math.floor(frames / 64000))
  for (let frame = 0; frame < frames; frame += stride) {
    const index = Math.floor(frame * bars.length / frames)
    for (let channel = 0; channel < format.channels; channel += 1) {
      const sample = data.getInt16(audio.start + (frame * format.channels + channel) * 2, true)
      bars[index] = Math.max(bars[index], Math.abs(sample) / 32768)
    }
  }
  return { bars, duration: frames / format.sampleRate }
}
