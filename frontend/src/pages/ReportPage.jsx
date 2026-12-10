import { Link, useParams } from 'react-router-dom'
import { ErrorState, LoadingState } from '../components/ui.jsx'
import usePrivateRead from '../hooks/usePrivateRead.js'

const titles = { message: 'Message analysis', audio: 'Audio analysis', financial: 'Financial assessment' }
const labels = {
  available: 'Available', unavailable: 'Unavailable', not_evaluated: 'Not evaluated',
  inconclusive: 'Inconclusive', detected: 'Detected', not_detected: 'Not detected',
  insufficient_history: 'Insufficient history', paused: 'Paused for review',
  ready_for_review: 'Ready for manual review', restricted: 'Restricted',
  caution: 'Caution', high: 'High', info: 'Informational',
}
const money = new Intl.NumberFormat('en-IN', { style: 'currency', currency: 'INR' })

function PrintableReport({ incident, kind }) {
  const result = incident.latestAnalysis
  const text = kind === 'audio' ? result.textAnalysis : result
  const findings = kind === 'financial' ? result.findings : text?.signals
  const model = kind === 'financial' ? result.messageModel : text?.modelEvidence
  const recommendations = (text?.recommendations ?? []).map((item) => typeof item === 'string' ? item : item.text)
  return <article className="account-panel printable-report">
    <header>
      <p>TrustGate AI</p>
      <h1>{titles[kind]} report</h1>
      <p>Reference {incident.id} · {new Date(incident.createdAt).toLocaleString()}</p>
    </header>
    <p>Analysis coverage {result.coverage}. All payments are simulated.</p>
    {model && <p>SMS spam model {labels[model.status] ?? model.status}{model.label && ` · ${model.label}`}{model.interpretation && ` · ${model.interpretation}`}</p>}
    {kind === 'financial' && <section>
      <h2>Simulator review</h2>
      <p>{money.format(result.payment.amountMinor / 100)} · {labels[result.provisionalStatus]}</p>
    </section>}
    {kind === 'audio' && <section>
      <h2>Recording findings</h2>
      <p>{result.metadata.durationSeconds.toFixed(2)} seconds · {result.metadata.sampleRate.toLocaleString()} Hz source</p>
      {result.acoustic.rmsDbfs != null && <p>Signal level {result.acoustic.rmsDbfs} dBFS</p>}
      <p>Speech transcription {labels[result.transcription.status]} · {result.transcription.reason}</p>
      <p>Synthetic voice check {labels[result.syntheticVoice.status]} · {result.syntheticVoice.reason}</p>
    </section>}
    <section>
      <h2>Security indicators</h2>
      {findings?.length ? <ul>{findings.map((item) => <li key={item.code}>
        <strong>{item.title}</strong> · {labels[item.status ?? item.severity] ?? item.status ?? item.severity}
        <p>{item.reason}</p>
      </li>)}</ul> : <p>No security indicators are available in this report.</p>}
    </section>
    {!!recommendations.length && <section><h2>Safety steps</h2><ul>{recommendations.map((item) => <li key={item}>{item}</li>)}</ul></section>}
    <section><h2>Evidence limits</h2>
      <p>Verify unexpected requests independently through a channel you already trust.</p>
      {!!result.limitations?.length && <ul>{result.limitations.map((item) => <li key={item}>{item}</li>)}</ul>}
    </section>
    <div className="report-actions">
      <button className="retry-button" type="button" onClick={() => window.print()}>Print or save as PDF</button>
      <Link to="/reports">Back to security reports</Link>
    </div>
  </article>
}

export default function ReportPage() {
  const { kind, id } = useParams()
  const known = Object.hasOwn(titles, kind)
  const path = kind === 'financial' ? '/financial/assessments/' : '/incidents/'
  const read = usePrivateRead(known ? `${path}${encodeURIComponent(id)}` : null)
  if (read.loading) return <LoadingState label="Loading your saved report…" />
  if (!known || read.error || read.data?.kind !== kind) return <ErrorState retry={read.error?.status === 503 ? read.retry : undefined}>This saved report is unavailable. <Link to="/reports">Open security reports</Link></ErrorState>
  return <PrintableReport incident={read.data} kind={kind} />
}
