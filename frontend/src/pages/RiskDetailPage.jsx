import { useRef, useState } from 'react'
import { ClipboardCheck, Download, ShieldAlert } from 'lucide-react'
import { motion, useReducedMotion } from 'motion/react'
import { Link, useParams } from 'react-router-dom'
import { Badge, ErrorState, LoadingState, PageHeader, Toast } from '../components/ui.jsx'
import usePrivateRead from '../hooks/usePrivateRead.js'
import { protectedRequest } from '../services/auth.js'
import { downloadJson } from '../services/reports.js'
import { concernLabels, money, readable } from '../services/risk.js'

const modalityLabels = {
  message: 'Message', audio: 'Audio', financial: 'Financial', beneficiary: 'Beneficiary', video: 'Video',
}
const dispositionLabels = {
  restricted: 'Simulation restricted', paused: 'Simulation review required', ready_for_review: 'Eligible for manual review',
}
const findingTone = { restriction: 'amber', high: 'amber', caution: 'amber', info: 'neutral' }
const observationLabels = {
  detected: 'Detected', not_detected: 'Checked: no finding', model_label: 'Classifier label',
  unavailable: 'Unavailable', not_evaluated: 'Not evaluated', inconclusive: 'Inconclusive',
  insufficient_history: 'Insufficient history', missing: 'Missing', stale: 'Stale',
}
const ruleLabels = {
  credential_guard: 'Credential requests take precedence',
  combined_warning_groups: 'Related warning types require independent review',
  observed_warning_group: 'One or more warning types were observed',
  limited_observed_warnings: 'Few warnings appeared in the checks that ran',
  insufficient_supported_checks: 'Available checks cannot support a concern category',
  binding_reassessment_required: 'The payment context needs reassessment',
  simulation_review_required: 'The simulator requires review',
  manual_review_only: 'Any action still requires manual review',
  prior_binding_restriction: 'An earlier restriction still applies to this payment context',
  classifier_rule_divergence: 'The SMS classifier returned ham alongside rule warnings',
}

function EvidencePanel({ name, observations, printable }) {
  return <details className="risk-evidence-panel" open={printable || undefined}>
    <summary>{name} evidence <span>{observations.filter(item => item.status === 'detected').length} observed</span></summary>
    <ul className="risk-findings">
      {observations.map(item => <li key={item.id}>
        <div className="risk-finding-title"><strong>{readable(item.code)}</strong>
          <Badge tone={findingTone[item.severity]}>{item.modelLabel ?? observationLabels[item.status]}</Badge>
        </div>
        <p>{item.description}</p>
        {item.provenance && <small>Producer {item.provenance.producerVersion} · result v{item.provenance.version}</small>}
      </li>)}
    </ul>
  </details>
}

function AssessmentContent({ record, printable }) {
  const { decision, observations, financialContext, sources } = record
  return <>
    <div className="risk-context">
      <div><strong>Coverage</strong><span>{readable(decision.coverage)}</span></div>
      <div><strong>Policy version</strong><span>{record.policyVersion}</span></div>
      <div><strong>Assessed</strong><span>{new Date(record.createdAt).toLocaleString()}</span></div>
      <div><strong>Verification</strong><span>Independent verification {decision.independentVerification}</span></div>
    </div>
    {financialContext && <section className="risk-section">
      <h3>Bound financial context</h3>
      <dl className="risk-context">
        <div><dt>Simulated amount</dt><dd>{money(financialContext.amountMinor)}</dd></div>
        <div><dt>Beneficiary reference</dt><dd>{financialContext.beneficiaryId}</dd></div>
        <div><dt>Destination / assessment version</dt><dd>{financialContext.destinationVersion} / {financialContext.assessmentVersion}</dd></div>
        <div><dt>Review state</dt><dd>{dispositionLabels[decision.disposition]}</dd></div>
      </dl>
      <p className="account-help">Reassess when the amount, beneficiary or supporting evidence changes.</p>
    </section>}
    <section className="risk-section">
      <h2>{printable ? 'Security findings' : '4. Review security findings'}</h2>
      {Object.entries(modalityLabels).map(([key, name]) => {
        const items = observations.filter(observation => observation.modality === key)
        return items.length ? <EvidencePanel key={key} name={name} observations={items} printable={printable} /> : null
      })}
      <h3>Evidence sources</h3>
      <ul className="risk-reference-list">{sources.map(source => <li key={source.analysisId}>
        {modalityLabels[source.kind]} · <code>{source.incidentId}</code> · {new Date(source.observedAt).toLocaleString()}
      </li>)}</ul>
      <h3>Applied decision rules</h3>
      <ul>{decision.appliedRules.map(rule => <li key={rule}>{ruleLabels[rule] ?? readable(rule)}</li>)}</ul>
      {!!decision.contradictions.length && <><h3>Findings that differ</h3>
        <ul>{decision.contradictions.map(code => <li key={code}>{ruleLabels[code] ?? readable(code)}</li>)}</ul>
      </>}
      {!!decision.missingEvidence.length && <><h3>Evidence gaps and model limits</h3>
        <ul className="risk-gaps">{decision.missingEvidence.map(code => <li key={code}>{readable(code)}</li>)}</ul>
      </>}
    </section>
    <section className="risk-section">
      <h2>{printable ? 'Recommended next actions' : '5. Review recommended actions'}</h2>
      <ul>{decision.recommendations.map(item => <li key={item}>{item}</li>)}</ul>
      {financialContext && !printable && <Link to={`/financial/assessments/${financialContext.assessmentId}`}>
        Open the linked financial assessment
      </Link>}
    </section>
    <p className="account-help">{record.simulationDisclosure}</p>
  </>
}

function ExplanationPanel({ id }) {
  const [consent, setConsent] = useState(false)
  const [language, setLanguage] = useState('en')
  const [state, setState] = useState({})
  const availability = usePrivateRead('/risk/availability')

  async function explain(event) {
    event.preventDefault()
    setState({ loading: true })
    try {
      const data = await protectedRequest(`/risk/assessments/${id}/explanation`, {
        method: 'POST', payload: { consent, language }, timeout: 20_000,
      })
      setState({ data })
    } catch {
      setState({ error: true })
    }
  }

  return <section className="account-panel risk-explanation">
    <h2>Explain this assessment</h2>
    <form onSubmit={explain}>
      <label className="risk-consent"><input type="checkbox" checked={consent}
        onChange={event => setConsent(event.target.checked)} /> Send minimized finding codes to Gemini for this explanation</label>
      {availability.data && <p className="account-help">Gemini {availability.data.gemini}. Local guidance is available.</p>}
      {consent && <label>Response language <select value={language} onChange={event => setLanguage(event.target.value)}>
        <option value="en">English</option><option value="hi">Hindi</option><option value="te">Telugu</option>
      </select></label>}
      <button type="submit" className="secondary-action" disabled={state.loading}>Explain findings</button>
    </form>
    {state.loading && <LoadingState label="Preparing explanation…" />}
    {state.error && <ErrorState>Could not prepare an explanation.</ErrorState>}
    {state.data && <div className="risk-advice" aria-live="polite">
      <Badge tone="cyan">{state.data.mode === 'gemini' ? 'Gemini explanation' : 'Local rule-based guidance'}</Badge>
      <p><strong>{state.data.summary}</strong></p><p>{state.data.explanation}</p>
      <ul>{state.data.nextSteps.map((item, index) => <li key={index}>{item}</li>)}</ul>
      <p className="account-help">Advice has no financial authority.</p>
    </div>}
  </section>
}

function SimulationAction({ record }) {
  const key = useRef(null)
  const [state, setState] = useState({})
  const financial = record.financialContext
  if (!financial || record.disposition === 'restricted') return null
  if (Date.parse(record.expiresAt) <= Date.now()) {
    return <p className="account-help">The review window ended. Run a fresh financial assessment.</p>
  }

  async function submit() {
    key.current ??= crypto.randomUUID()
    setState({ pending: true })
    try {
      const result = await protectedRequest('/simulated-transactions', {
        method: 'POST', idempotencyKey: key.current,
        payload: { incidentId: record.subjectId, assessmentId: financial.assessmentId },
      })
      setState({ result })
    } catch (error) {
      setState({ error })
    }
  }

  return <div className="risk-actions">
    {state.result ? <Link to={`/simulations/${state.result.id}`}>View recorded simulation</Link>
      : <button type="button" className="secondary-action" disabled={state.pending} onClick={submit}>
        {state.pending ? 'Recording simulated request…' : 'Record simulated request'}
      </button>}
    {state.error && <ErrorState>{state.error.message === 'credential_disclosure'
      ? 'The server restricted this request. Keep credentials private.'
      : 'The simulator could not record the request. Review the current financial assessment.'}</ErrorState>}
  </div>
}

export default function RiskDetailPage({ printable = false }) {
  const { id } = useParams()
  const safeId = /^[0-9a-f]{24}$/.test(id ?? '') ? id : null
  const read = usePrivateRead(safeId ? `/risk/assessments/${safeId}` : null)
  const [download, setDownload] = useState('idle')
  const reduced = useReducedMotion()

  async function exportReport() {
    setDownload('pending')
    try {
      const report = await protectedRequest(`/risk/assessments/${safeId}/report`)
      downloadJson(report, `trustgate-risk-report-${safeId}.json`)
      setDownload('done')
    } catch {
      setDownload('error')
    }
  }

  if (read.loading) return <LoadingState label="Loading saved assessment…" />
  if (!read.data) return <ErrorState retry={read.error?.status === 503 ? read.retry : undefined}>
    This assessment is unavailable. <Link to="/risk">Open central risk assessment</Link>
  </ErrorState>
  const record = read.data

  if (printable) return <article className="account-panel printable-report risk-result">
    <p>TrustGate AI</p><h1>Combined risk assessment report</h1>
    <p>Reference {record.id}</p><h2>{concernLabels[record.concern]}</h2>
    <AssessmentContent record={record} printable />
    <div className="report-actions"><button className="retry-button" type="button" onClick={() => window.print()}>Print or save as PDF</button>
      <Link to={`/risk/${id}`}>Back to assessment</Link></div>
  </article>

  return <>
    <PageHeader title="Combined risk findings" icon={ClipboardCheck}
      action={<Link to="/risk" className="secondary-action">Back to assessments</Link>} />
    <motion.article className={`account-panel risk-result risk-${record.concern}`}
      initial={reduced ? false : { opacity: 0, y: 10 }} animate={{ opacity: 1, y: 0 }}>
      <div className="risk-banner"><ShieldAlert aria-hidden="true" /><h2>{concernLabels[record.concern]}</h2></div>
      <p>{record.decision.recommendations[0]}</p>
      <AssessmentContent record={record} />
      <SimulationAction key={id} record={record} />
      <div className="risk-actions">
        <button className="secondary-action" type="button" disabled={download === 'pending'} onClick={exportReport}>
          <Download size={17} aria-hidden="true" /> {download === 'pending' ? 'Preparing report…' : 'Download combined report (JSON)'}
        </button>
        <Link className="secondary-action" to={`/risk/${id}/report`}>Open printable report</Link>
      </div>
      {download === 'error' && <ErrorState>Could not download the report.</ErrorState>}
      {download === 'done' && <Toast onDismiss={() => setDownload('idle')}>Report download started</Toast>}
    </motion.article>
    <ExplanationPanel key={id} id={id} />
  </>
}
