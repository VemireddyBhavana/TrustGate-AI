import { useEffect, useRef, useState } from 'react'
import { Link, useParams } from 'react-router-dom'
import useRead from '../hooks/usePrivateRead.js'
import { protectedRequest } from '../services/auth.js'

const MAX_BYTES = 25 * 1024 * 1024

function feedback(error) {
  if (error?.status === 401) return 'Your session ended. Sign in again.'
  if (error?.status === 413) return 'The video exceeds the 25 MB upload limit.'
  if (error?.status === 422) return 'The selected file is not a supported, readable video.'
  if (error?.status === 503) return 'The video service is unavailable.'
  return 'The video could not be analyzed. Try again shortly.'
}

export function VideoResult({ incident }) {
  const analysis = incident.latestAnalysis
  const metadata = analysis.metadata
  const visual = analysis.visualAnalysis
  const audio = analysis.audio
  const speech = audio.analysis?.transcription
  const textAnalysis = audio.analysis?.textAnalysis
  return (
    <article className="account-panel scan-result" aria-label="Video analysis result">
      <header>
        <h2>Video analysis result</h2>
        <p className="account-help">{incident.preview || incident.source} · {new Date(incident.createdAt).toLocaleString()}</p>
        <Link to="/incidents">View incident history</Link>
      </header>
      <section className="result-section">
        <h3>Video metadata</h3>
        <p>{metadata.durationSeconds ? `${metadata.durationSeconds.toFixed(2)} seconds` : 'Duration unavailable'} · {metadata.resolution || 'Resolution unavailable'} · {metadata.frameRate ? `${metadata.frameRate.toFixed(2)} fps` : 'Frame rate unavailable'}</p>
        <p className="account-help">Codec: {metadata.videoCodec || 'Unknown'} · Container: {metadata.containerFormat}</p>
      </section>
      <section className="result-section">
        <h3>Frame and face evidence</h3>
        <p>{analysis.frameSampling.extractedCount} of {analysis.frameSampling.requestedCount} requested frames extracted.</p>
        <p>{analysis.faceDetection.detectedFaceCount} face detections across {analysis.faceDetection.framesContainingFaces} sampled frames.</p>
        <p>Face coverage: {(analysis.faceDetection.faceCoverageRatio * 100).toFixed(1)}%.</p>
        <p className="account-help">Blur score: {analysis.videoQuality.blurScore ?? 'Unavailable'} · Brightness: {analysis.videoQuality.brightness ?? 'Unavailable'}</p>
        {analysis.faceDetection.limitations.map((item) => <p className="account-help" key={item}>{item}</p>)}
      </section>
      <section className="result-section">
        <h3>Visual deepfake model</h3>
        <p>{visual.status === 'unavailable' || visual.status === 'blocked' ? 'Model unavailable / Not evaluated' : visual.status}</p>
        {visual.message && <p className="account-help">{visual.message}</p>}
        <p className="account-help">No manipulation indicators found does not establish authenticity.</p>
      </section>
      <section className="result-section">
        <h3>Audio track</h3>
        <p>{audio.extractionStatus === 'no_audio_track' ? 'No audio track' : audio.extractionStatus === 'extracted' ? 'Audio extracted' : 'Audio unavailable'}</p>
        {audio.extractionDetails && <p className="account-help">{JSON.stringify(audio.extractionDetails)}</p>}
        <p className="account-help">Speech analysis: {speech?.status || audio.analysis.status}</p>
        {speech?.transcript && <p><strong>Saved transcript:</strong> {speech.transcript}</p>}
        {textAnalysis?.signals?.length > 0 && <ul>{textAnalysis.signals.map((signal) => <li key={signal.code}>{signal.code}: {signal.evidence || signal.status}</li>)}</ul>}
        {textAnalysis?.credentialDisclosure && <p className="account-error">Credential disclosure warning. Keep OTPs, passwords, and PINs private.</p>}
        <p className="account-help">Synthetic voice analysis: Not evaluated. No validated synthetic-voice model is configured.</p>
      </section>
      <section className="result-section">
        <h3>Security findings</h3>
        {analysis.securityFindings.scamIndicators.length === 0 && <p>No submitted-text or integrated-audio indicators are available in this result.</p>}
        {analysis.securityFindings.credentialDisclosure && <p className="account-error">Keep OTP, PIN, and password private.</p>}
      </section>
      <section className="result-section">
        <h3>Recommended safety actions</h3>
        <ul>{analysis.recommendedSafetyActions.map((action) => <li key={action}>{action}</li>)}</ul>
      </section>
      <section className="result-section">
        <h3>Limitations</h3>
        <ul>{analysis.limitations.map((item) => <li key={item}>{item}</li>)}</ul>
      </section>
    </article>
  )
}

export function VideoScannerPage() {
  const availability = useRead('/analysis/video/availability')
  const [file, setFile] = useState(null)
  const [preview, setPreview] = useState('')
  const [incident, setIncident] = useState(null)
  const [error, setError] = useState(null)
  const [pending, setPending] = useState(false)
  const [processingStatus, setProcessingStatus] = useState('')
  const [activeJob, setActiveJob] = useState(null)
  const [notice, setNotice] = useState('')
  const [consent, setConsent] = useState(false)
  const inFlight = useRef(false)
  const idempotencyKey = useRef(null)

  useEffect(() => {
    if (!file) {
      setPreview('')
      return undefined
    }
    const url = URL.createObjectURL(file)
    setPreview(url)
    return () => URL.revokeObjectURL(url)
  }, [file])

  async function analyze(event) {
    event.preventDefault()
    if (!file || !consent || inFlight.current) return
    inFlight.current = true
    setPending(true)
    setError(null)
    setNotice('')
    setIncident(null)
    setProcessingStatus('Uploading video')
    const form = new FormData()
    idempotencyKey.current ||= crypto.randomUUID()
    const extension = file.name.match(/\.(mp4|mov|webm|avi|mkv)$/i)?.[1]?.toLowerCase() || 'video'
    form.append('file', file, `upload.${extension}`)
    form.append('consent', 'true')
    try {
      const submission = await protectedRequest('/analysis/video', {
        method: 'POST',
        formData: form,
        idempotencyKey: idempotencyKey.current,
        timeout: 30000,
      })
      if (submission.latestAnalysis) {
        setIncident(submission)
        idempotencyKey.current = null
        return
      }
      const jobId = submission.jobId
      if (!jobId) throw new Error('The video job response was incomplete.')
      setActiveJob({ jobId, status: 'queued' })
      for (;;) {
        const job = await protectedRequest(`/analysis/video/jobs/${encodeURIComponent(jobId)}`)
        setActiveJob({ jobId, status: job.status })
        setProcessingStatus(job.status === 'queued' ? 'Video analysis is queued' : job.status === 'running' ? 'Video analysis is processing' : job.status === 'cancelled' ? 'Video analysis was cancelled' : 'Video analysis is ready')
        if (job.status === 'completed' && job.incident) {
          setIncident(job.incident)
          idempotencyKey.current = null
          return
        }
        if (job.status === 'cancelled') {
          setNotice('Queued video analysis was cancelled.')
          idempotencyKey.current = null
          return
        }
        if (job.status === 'failed') {
          idempotencyKey.current = null
          const failure = new Error(job.errorCode || 'video_processing_failed')
          failure.status = 422
          throw failure
        }
        if (job.status === 'ready') {
          setProcessingStatus('Saving the completed analysis')
          setIncident(await protectedRequest(
            `/analysis/video/jobs/${encodeURIComponent(jobId)}/complete`,
            { method: 'POST' },
          ))
          idempotencyKey.current = null
          return
        }
        await new Promise((resolve) => window.setTimeout(resolve, 1000))
      }
    } catch (issue) {
      setError(issue)
    } finally {
      setActiveJob(null)
      inFlight.current = false
      setPending(false)
      setProcessingStatus('')
    }
  }

  return (
    <>
      <section className="account-panel">
        <header><h1>Analyze a video</h1><p className="account-help">Submit consented or synthetic media only. Personal recordings and credentials should not be uploaded.</p></header>
        <p role="status" className="account-help">
          {availability.loading ? 'Checking video processing...' : availability.error ? 'Video processing availability could not be checked.' : availability.data?.status === 'available' ? `Video analysis is enabled. Speech analysis: ${availability.data.speechAnalysis}; visual model: ${availability.data.visualModel}.` : availability.data?.status === 'worker_unavailable' ? 'Video analysis is configured, but the isolated worker is unavailable.' : 'Video analysis is disabled in this local configuration.'}
        </p>
        <form className="account-form" onSubmit={analyze} aria-busy={pending}>
          <label htmlFor="video-file">Video file</label>
          <input id="video-file" type="file" accept=".mp4,.mov,.webm,.avi,.mkv,video/mp4,video/quicktime,video/webm,video/x-msvideo,video/x-matroska"
            onChange={(event) => { setFile(event.target.files?.[0] || null); idempotencyKey.current = null }} disabled={pending} />
          {file && <p className="account-help">{file.name} · {(file.size / 1024 / 1024).toFixed(2)} MB</p>}
          {preview && <video className="video-preview" src={preview} controls preload="metadata" aria-label="Selected video preview" />}
          <label className="finance-checkbox"><input type="checkbox" checked={consent} onChange={(event) => setConsent(event.target.checked)} disabled={pending} />I have permission to submit and analyze this recording.</label>
          <p className="account-help">MP4, MOV, WebM, AVI, or MKV · maximum 25 MB · maximum 60 seconds · maximum 1920×1080</p>
          <button type="submit" className="retry-button" disabled={!file || !consent || pending || availability.loading || availability.data?.status !== 'available' || file.size > MAX_BYTES || file.size === 0}>
            {pending ? 'Analyzing…' : 'Analyze video'}
          </button>
          {pending && <p role="status">{processingStatus}</p>}
          {pending && activeJob?.status === 'queued' && <button type="button" className="retry-button"
            onClick={async () => {
              try {
                await protectedRequest('/analysis/video/jobs/' + encodeURIComponent(activeJob.jobId) + '/cancel', { method: 'POST' })
              } catch (issue) {
                setError(issue)
              }
            }}>Cancel queued analysis</button>}
        </form>
        {error && <p className="account-error" role="alert">{feedback(error)}</p>}
        {notice && <p className="account-help" role="status">{notice}</p>}
      </section>
      {incident && <div aria-live="polite"><VideoResult incident={incident} /></div>}
    </>
  )
}

export function VideoDetailPage() {
  const { id } = useParams()
  const state = useRead(`/incidents/${encodeURIComponent(id)}`)
  if (state.loading) return <p role="status">Loading incident…</p>
  if (state.error) return <p className="account-error" role="alert">This video incident is unavailable.</p>
  return <VideoResult incident={state.data} />
}
