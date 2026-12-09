import { useEffect, useState } from 'react'
import { Link } from 'react-router-dom'
import usePrivateRead from '../hooks/usePrivateRead.js'
import { protectedRequest } from '../services/auth.js'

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
  const [consent, setConsent] = useState(false)
  const [pending, setPending] = useState(false)
  const [error, setError] = useState(null)
  const [incident, setIncident] = useState(null)
  const limits = config.data
  const valid = file && /\.wav$/i.test(file.name) && file.size > 0 && file.size <= limits?.maxBytes

  useEffect(() => {
    if (preview) return () => URL.revokeObjectURL(preview)
  }, [preview])

  function selectFile(event) {
    const next = event.target.files[0] ?? null
    setFile(next)
    setPreview(next && /\.wav$/i.test(next.name) && next.size <= limits?.maxBytes
      ? URL.createObjectURL(next) : '')
    setConsent(false)
  }

  async function submit(event) {
    event.preventDefault()
    if (!valid || !consent || pending || limits?.status !== 'available') return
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
          <fieldset className="account-form" disabled={pending || limits?.status !== 'available'}>
            <label>WAV recording<input name="file" type="file" accept=".wav,audio/wav,audio/x-wav" required onChange={selectFile} /></label>
            {file && <p className="account-help">Selected file size {bytes(file.size)}.</p>}
            {file && !valid && <p className="account-error">Choose a non-empty WAV within the file limit.</p>}
            {valid && preview && <audio controls src={preview} preload="none" aria-label="Local recording preview" className="local-audio-preview" />}
            <label>Speech language<select name="languageHint" defaultValue="auto">
              <option value="auto">Auto-detect</option><option value="en">English</option><option value="hi">Hindi</option><option value="te">Telugu</option>
            </select></label>
            <label className="finance-checkbox"><input type="checkbox" checked={consent} onChange={(event) => setConsent(event.target.checked)} required />I own this recording or have permission to analyze it.</label>
            <button className="retry-button" type="submit" disabled={!valid || !consent || pending}>Analyze audio</button>
          </fieldset>
        </form>
        {pending && <p role="status">Processing the recording locally…</p>}
        {error && <p role="alert" className="account-error">{uploadError(error)}</p>}
      </section>
      {incident && <div aria-live="polite"><AudioResult incident={incident} /></div>}
    </>
  )
}
