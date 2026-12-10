import { useCallback, useEffect, useRef, useState } from 'react'
import { Link } from 'react-router-dom'
import usePrivateRead from '../hooks/usePrivateRead.js'
import { protectedRequest } from '../services/auth.js'
import { convertRecordingToWav, readWavPreview } from '../services/audioRecording.js'
import ReportDownloadButton from '../components/ReportDownloadButton.jsx'

const statuses = {
  available: 'Available', unavailable: 'Unavailable', not_evaluated: 'Not evaluated', inconclusive: 'Inconclusive',
}
const languages = { en: 'English', hi: 'Hindi', te: 'Telugu' }
const quality = {
  silent_or_very_quiet: 'Silent or very quiet recording',
  mostly_quiet: 'Most of the recording is quiet',
  clipping: 'Some samples reached the recording limit',
  short_recording: 'Less than one second of audio',
}
const money = new Intl.NumberFormat('en-IN', { style: 'currency', currency: 'INR' })
const bytes = (size) => `${(size / 1024 / 1024).toFixed(2)} MiB`

function uploadError(error) {
  if (error.status === 401) return 'Your session expired. Sign in again.'
  if (error.status === 413) return 'Choose a smaller WAV recording.'
  if (error.message === 'audio_duration') return 'Choose a recording within the displayed duration limit.'
  if (error.status === 415 || error.status === 422) return 'Choose a valid 16-bit PCM WAV and confirm permission.'
  if (error.status === 429) return 'The audio scan limit was reached. Wait and try again.'
  if (error.status === 408) return 'The upload timed out. Try a smaller file.'
  return 'Audio analysis is unavailable right now. Check the local service and try again.'
}

function audioError(error, limits) {
  if (error.message === 'recording_unsupported') return 'Microphone recording is not supported by this browser. Upload a 16-bit PCM WAV instead.'
  if (error.message === 'recording_empty') return 'No audio was captured. Check the microphone and try again.'
  if (error.message === 'recording_too_long') return `The recording exceeded ${limits.maxDurationSeconds} seconds. Try again with a shorter recording.`
  if (error.name === 'NotAllowedError' || error.name === 'SecurityError') return 'Microphone access was denied. Allow microphone access or upload a WAV recording.'
  if (error.name === 'NotFoundError') return 'No microphone was found. Connect a microphone or upload a WAV recording.'
  if (error.name === 'NotReadableError') return 'The microphone is busy or unavailable. Close other recording apps and try again.'
  if (error.message === 'recording_too_large') return 'Recording stopped because it exceeded the local audio size limit. Try a shorter recording.'
  if (error.message === 'recording_failed') return 'The browser could not finish recording. Try again or upload a WAV recording.'
  if (error.message === 'recording_conversion_failed') return 'The browser could not convert this recording. Upload a 16-bit PCM WAV recording instead.'
  return uploadError(error)
}

function measurement(value, unit = '') {
  return value == null ? 'Unavailable' : `${value}${unit}`
}

export function AudioResult({ incident }) {
  const data = incident.latestAnalysis
  const speech = data.transcription
  const meta = data.metadata
  const audio = data.acoustic
  const text = data.textAnalysis
  const hasTextAmounts = Boolean(text?.amounts.length)
  return (
    <article className="account-panel scan-result" aria-label="Audio analysis result">
      <header>
        <h2>Audio analysis result</h2>
        <p className="account-help">{new Date(incident.createdAt).toLocaleString()} · {data.coverage} coverage</p>
        <Link to={`/financial?incident=${encodeURIComponent(incident.id)}`}>Assess a simulated payment for this recording</Link>
        <Link to={`/ai-assistant?incident=${encodeURIComponent(incident.id)}`}>Explain these findings</Link>
        <ReportDownloadButton incident={incident} />
      </header>
      <section className="result-section">
        <h3>Speech transcript</h3>
        <p>{statuses[speech.status]} · {speech.reason}</p>
        {speech.language && <p>Language {languages[speech.language] ?? speech.language} ({speech.languageSource === 'hint' ? 'selected hint' : 'model detection'})</p>}
        {speech.languageScore != null && <p className="account-help">Uncalibrated language score {speech.languageScore.toFixed(2)}</p>}
        {speech.model && <p className="account-help">Model {speech.model}</p>}
        {speech.transcript && <p className="finding-evidence">{speech.transcript}</p>}
        {speech.segments.length > 0 && <details><summary>Segment timestamps</summary>
          <ol>{speech.segments.map((item, index) => <li key={index}>{item.startSeconds}–{item.endSeconds} s · {item.text}</li>)}</ol>
        </details>}
      </section>
      <section className="result-section">
        <h3>Recording measurements</h3>
        <p>{meta.durationSeconds.toFixed(2)} s · {meta.sampleRate.toLocaleString()} Hz source · {meta.channels} channel{meta.channels === 1 ? '' : 's'}</p>
        <ul>
          <li>Level {measurement(audio.rmsDbfs, ' dBFS')}</li>
          <li>Quiet frames {(audio.silenceRatio * 100).toFixed(1)}%</li>
          <li>Clipped samples {(audio.clippingRatio * 100).toFixed(2)}%</li>
          <li>Frequency center {measurement(audio.spectralCentroidHz, ' Hz')}</li>
          <li>Frequency spread {measurement(audio.spectralBandwidthHz, ' Hz')}</li>
          <li>85% energy cutoff {measurement(audio.spectralRolloffHz, ' Hz')}</li>
          <li>Zero-crossing rate {measurement(audio.zeroCrossingRate)}</li>
        </ul>
        {data.qualityFindings.length > 0 && <p>{data.qualityFindings.map((code) => quality[code] ?? code).join(' · ')}</p>}
      </section>
      <section className="result-section">
        <h3>Synthetic voice check</h3>
        <p>{statuses[data.syntheticVoice.status]} · {data.syntheticVoice.reason}</p>
      </section>
      <section className="result-section">
        <h3>Transcript-derived security findings</h3>
        {text?.credentialDisclosure && <p className="account-error" role="alert">Credential request detected. Keep your OTP, PIN, and password private.</p>}
        {text ? (
          <>
            {text.signals.length > 0 ? <ul className="finding-list">{text.signals.map((signal) => (
              <li key={signal.code}><strong>{signal.title}</strong><p>{signal.reason}</p></li>
            ))}</ul> : <p>No supported wording indicators were detected in the available transcript.</p>}
            {text.financialIntent && <p>Payment wording detected. {hasTextAmounts
              ? `Possible INR amounts ${text.amounts.map((amount) => money.format(amount.amountMinor / 100)).join(', ')}. Confirm the intended amount.`
              : 'A usable INR amount was not retained.'}</p>}
            <ul>{text.recommendations.map((tip) => <li key={tip.code}>{tip.text}</li>)}</ul>
          </>
        ) : <p>Wording checks were not evaluated because there is no usable transcript. Verify unexpected requests independently.</p>}
        <ul>{data.limitations.map((line) => <li key={line}>{line}</li>)}</ul>
      </section>
    </article>
  )
}

export default function AudioScanner() {
  const config = usePrivateRead('/analysis/audio/availability')
  const [file, setFile] = useState(null)
  const [preview, setPreview] = useState('')
  const [waveformPreview, setWaveformPreview] = useState(null)
  const [consent, setConsent] = useState(false)
  const [pending, setPending] = useState(false)
  const [recording, setRecording] = useState(false)
  const [requestingMicrophone, setRequestingMicrophone] = useState(false)
  const [converting, setConverting] = useState(false)
  const [recordingStartedAt, setRecordingStartedAt] = useState(null)
  const [elapsedSeconds, setElapsedSeconds] = useState(0)
  const [waveform, setWaveform] = useState([])
  const [error, setError] = useState(null)
  const [incident, setIncident] = useState(null)
  const fileInput = useRef(null)
  const recorderRef = useRef(null)
  const streamRef = useRef(null)
  const audioContextRef = useRef(null)
  const waveformTimer = useRef(null)
  const recordingTimer = useRef(null)
  const recordingChunks = useRef([])
  const recordedBytes = useRef(0)
  const recordingTooLarge = useRef(false)
  const recordingFailed = useRef(false)
  const requestingPermission = useRef(false)
  const mounted = useRef(false)
  const limits = config.data
  const valid = file && /\.wav$/i.test(file.name) && file.size > 0 && file.size <= limits?.maxBytes
  const clip = waveformPreview?.file === file ? waveformPreview.data : null
  const tooLong = clip && clip.duration > limits?.maxDurationSeconds

  const closeAudioContext = useCallback((context) => {
    if (!context || context.state === 'closed') return
    void context.close().catch(() => {
      if (mounted.current) setError(new Error('recording_failed'))
    })
  }, [])

  const stopCaptureResources = useCallback(() => {
    window.clearTimeout(recordingTimer.current)
    window.clearInterval(waveformTimer.current)
    streamRef.current?.getTracks().forEach((track) => track.stop())
    streamRef.current = null
    closeAudioContext(audioContextRef.current)
    audioContextRef.current = null
    if (mounted.current) setWaveform([])
  }, [closeAudioContext])

  useEffect(() => {
    mounted.current = true
    return () => {
      mounted.current = false
      if (recorderRef.current?.state === 'recording') recorderRef.current.stop()
      stopCaptureResources()
    }
  }, [stopCaptureResources])

  useEffect(() => {
    if (preview) return () => URL.revokeObjectURL(preview)
  }, [preview])

  useEffect(() => {
    if (!valid) return undefined
    let active = true
    readWavPreview(file).then((data) => {
      if (active) setWaveformPreview({ file, data })
    }).catch(() => {})
    return () => { active = false }
  }, [file, valid])

  useEffect(() => {
    if (!recording || recordingStartedAt === null) return undefined
    const timer = window.setInterval(() => {
      setElapsedSeconds(Math.min(Math.floor((Date.now() - recordingStartedAt) / 1000), limits?.maxDurationSeconds ?? 0))
    }, 250)
    return () => window.clearInterval(timer)
  }, [recording, recordingStartedAt, limits?.maxDurationSeconds])

  function selectFile(next) {
    setFile(next)
    setWaveformPreview(null)
    setPreview(next && /\.wav$/i.test(next.name) && next.size <= limits?.maxBytes
      ? URL.createObjectURL(next) : '')
    setConsent(false)
    setError(null)
  }

  function dropFile(event) {
    event.preventDefault()
    if (pending || converting || recording || requestingMicrophone || limits?.status !== 'available') return
    if (event.dataTransfer.files.length !== 1) return
    if (fileInput.current) fileInput.current.value = ''
    selectFile(event.dataTransfer.files[0])
  }

  function drawWaveform(analyser) {
    const samples = new Uint8Array(analyser.fftSize)
    waveformTimer.current = window.setInterval(() => {
      analyser.getByteTimeDomainData(samples)
      const bars = Array.from({ length: 32 }, (_, index) => {
        const start = Math.floor(index * samples.length / 32)
        const end = Math.max(start + 1, Math.floor((index + 1) * samples.length / 32))
        let amplitude = 0
        for (let sample = start; sample < end; sample += 1) amplitude += Math.abs(samples[sample] - 128)
        return Math.min(1, amplitude / (end - start) / 48)
      })
      if (mounted.current) setWaveform(bars)
    }, 100)
  }

  async function finishRecording(recorder) {
    recorderRef.current = null
    stopCaptureResources()
    if (mounted.current) {
      setRecording(false)
      setRecordingStartedAt(null)
    }
    if (!mounted.current || recordingTooLarge.current || recordingFailed.current) {
      recordingFailed.current = false
      return
    }

    const captured = new Blob(recordingChunks.current, { type: recorder.mimeType || 'audio/webm' })
    recordingChunks.current = []
    if (!captured.size) {
      setError(new Error('recording_empty'))
      return
    }

    setConverting(true)
    try {
      const wav = await convertRecordingToWav(captured, limits.maxDurationSeconds)
      if (wav.size > limits.maxBytes) throw new Error('recording_too_large')
      if (!mounted.current) return
      const next = new File([wav], 'microphone-recording.wav', { type: 'audio/wav' })
      if (fileInput.current) fileInput.current.value = ''
      selectFile(next)
    } catch (issue) {
      if (mounted.current) {
        setError(issue.message === 'recording_too_long' || issue.message === 'recording_too_large' || issue.message === 'recording_unsupported' || issue.message === 'recording_empty'
          ? issue : new Error('recording_conversion_failed'))
      }
    } finally {
      if (mounted.current) setConverting(false)
    }
  }

  async function startRecording() {
    if (requestingPermission.current || recorderRef.current) return
    const MediaRecorderConstructor = window.MediaRecorder
    const AudioContextConstructor = window.AudioContext ?? window.webkitAudioContext
    const OfflineAudioContextConstructor = window.OfflineAudioContext ?? window.webkitOfflineAudioContext
    if (!limits || !navigator.mediaDevices?.getUserMedia || !MediaRecorderConstructor || !AudioContextConstructor || !OfflineAudioContextConstructor) {
      setError(new Error('recording_unsupported'))
      return
    }

    setError(null)
    recordingTooLarge.current = false
    recordingFailed.current = false
    recordedBytes.current = 0
    recordingChunks.current = []
    requestingPermission.current = true
    setRequestingMicrophone(true)
    try {
      const stream = await navigator.mediaDevices.getUserMedia({ audio: true })
      if (!mounted.current) {
        stream.getTracks().forEach((track) => track.stop())
        return
      }
      streamRef.current = stream
      const audioContext = new AudioContextConstructor()
      audioContextRef.current = audioContext
      const analyser = audioContext.createAnalyser()
      analyser.fftSize = 1024
      audioContext.createMediaStreamSource(stream).connect(analyser)
      const mimeType = ['audio/webm;codecs=opus', 'audio/ogg;codecs=opus', 'audio/mp4']
        .find((type) => MediaRecorderConstructor.isTypeSupported?.(type))
      const recorder = new MediaRecorderConstructor(stream, {
        ...(mimeType ? { mimeType } : {}),
        audioBitsPerSecond: 64_000,
      })
      recorderRef.current = recorder
      recorder.ondataavailable = (event) => {
        if (!mounted.current || !event.data.size || recordingTooLarge.current) return
        recordedBytes.current += event.data.size
        if (recordedBytes.current > limits.maxBytes) {
          recordingTooLarge.current = true
          recordingChunks.current = []
          setError(new Error('recording_too_large'))
          if (recorder.state === 'recording') recorder.stop()
          return
        }
        recordingChunks.current.push(event.data)
      }
      recorder.onerror = () => {
        recordingFailed.current = true
        if (mounted.current) setError(new Error('recording_failed'))
        if (recorder.state === 'recording') recorder.stop()
      }
      recorder.onstop = () => { void finishRecording(recorder) }
      recorder.start(1000)
      selectFile(null)
      if (fileInput.current) fileInput.current.value = ''
      setRecording(true)
      setRecordingStartedAt(Date.now())
      setElapsedSeconds(0)
      drawWaveform(analyser)
      recordingTimer.current = window.setTimeout(() => {
        if (recorder.state === 'recording') recorder.stop()
      }, limits.maxDurationSeconds * 1000)
    } catch (issue) {
      stopCaptureResources()
      if (mounted.current) {
        const browserErrors = ['NotAllowedError', 'SecurityError', 'NotFoundError', 'NotReadableError']
        setError(browserErrors.includes(issue.name) ? issue : new Error('recording_failed'))
        setRecording(false)
        setRecordingStartedAt(null)
      }
    } finally {
      requestingPermission.current = false
      if (mounted.current) setRequestingMicrophone(false)
    }
  }

  function stopRecording() {
    if (recorderRef.current?.state === 'recording') recorderRef.current.stop()
  }

  async function submit(event) {
    event.preventDefault()
    if (!valid || tooLong || !consent || pending || limits?.status !== 'available') return
    const formData = new FormData(event.currentTarget)
    formData.set('file', file)
    formData.set('consent', 'true')
    setPending(true)
    setError(null)
    setIncident(null)
    try {
      setIncident(await protectedRequest('/analysis/audio', { method: 'POST', formData, timeout: 125_000 }))
    } catch (issue) {
      setError(issue)
    } finally {
      setPending(false)
    }
  }

  return (
    <>
      <section className="account-panel">
        <header>
          <h1>Scan a recording</h1>
          <p className="account-help">Use recordings you own or have permission to analyze. Raw audio is processed locally and removed after the scan.</p>
        </header>
        {config.loading && <p role="status">Checking audio tools…</p>}
        {config.error && <p role="alert" className="account-error">Audio availability could not be checked. <button type="button" onClick={config.retry}>Try again</button></p>}
        {limits && <p className="account-help">16-bit PCM WAV · up to {bytes(limits.maxBytes)} and {limits.maxDurationSeconds} seconds.</p>}
        {limits?.status === 'unavailable' && <p role="status">{limits.reason}</p>}
        {limits?.status === 'available' && limits.transcription.status !== 'available' && <p role="status">{limits.transcription.reason} Recording measurements remain available.</p>}
        <form className="account-form" onSubmit={submit} aria-busy={pending}>
          <div className="audio-capture-controls">
            {!recording && <button className="secondary-action" type="button" onClick={startRecording} disabled={pending || converting || requestingMicrophone || limits?.status !== 'available'}>Record with microphone</button>}
            {requestingMicrophone && <p role="status">Waiting for microphone permission…</p>}
            {recording && <>
              <p role="status">Recording in this browser: {elapsedSeconds} / {limits?.maxDurationSeconds} seconds. Audio is not uploaded until you analyze it.</p>
              <div className="audio-waveform" aria-hidden="true">{waveform.map((level, index) => <span key={index} style={{ transform: `scaleY(${Math.max(0.08, level)})` }} />)}</div>
              <button className="secondary-action" type="button" onClick={stopRecording}>Stop recording</button>
            </>}
            {converting && <p role="status">Converting the recording to 16-bit PCM WAV in this browser…</p>}
            <p className="account-help">Microphone audio stays in this page until you submit it with consent. You can also upload a WAV recording.</p>
          </div>
          {error && <p role="alert" className="account-error">{audioError(error, limits ?? { maxDurationSeconds: 0 })}</p>}
          <fieldset className="account-form" disabled={pending || converting || recording || requestingMicrophone || limits?.status !== 'available'}>
            <div className="audio-drop" onDragOver={(event) => event.preventDefault()} onDrop={dropFile}>
              <label>WAV recording<input ref={fileInput} name="file" type="file" accept=".wav,audio/wav,audio/x-wav" onChange={(event) => selectFile(event.target.files[0] ?? null)} /></label>
              <p className="account-help">Drop one WAV here or choose a file.</p>
            </div>
            {file && <div className="scanner-nav">
              <p className="account-help">Selected file size {bytes(file.size)}{clip && ` · ${clip.duration.toFixed(2)} seconds`}.</p>
              <button type="button" className="secondary-action" onClick={() => {
                if (fileInput.current) fileInput.current.value = ''
                selectFile(null)
                fileInput.current?.focus()
              }}>Remove recording</button>
            </div>}
            {file && !valid && <p className="account-error">Choose a non-empty WAV within the file limit.</p>}
            {tooLong && <p className="account-error">Choose a recording no longer than {limits.maxDurationSeconds} seconds.</p>}
            {clip && <div className="audio-waveform" role="img" aria-label="Waveform of selected recording">
              {clip.bars.map((level, index) => <span key={index} style={{ transform: `scaleY(${level})` }} />)}
            </div>}
            {valid && preview && <audio controls src={preview} preload="metadata" aria-label="Local recording preview" className="local-audio-preview" />}
            <label>Speech language<select name="languageHint" defaultValue="auto">
              <option value="auto">Auto-detect</option><option value="en">English</option><option value="hi">Hindi</option><option value="te">Telugu</option>
            </select></label>
            <label className="finance-checkbox"><input type="checkbox" checked={consent} onChange={(event) => setConsent(event.target.checked)} required />I own this recording or have permission to analyze it.</label>
            <button className="retry-button" type="submit" disabled={!valid || tooLong || !consent || pending}>Analyze audio</button>
          </fieldset>
        </form>
        {pending && <p role="status">Processing the recording locally…</p>}
      </section>
      {incident && <div aria-live="polite"><AudioResult incident={incident} /></div>}
    </>
  )
}
