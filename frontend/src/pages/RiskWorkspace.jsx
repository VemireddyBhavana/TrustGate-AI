import { useEffect, useId, useRef, useState } from 'react'
import { ClipboardList, ShieldAlert } from 'lucide-react'
import { motion, useReducedMotion } from 'motion/react'
import { Link, useNavigate } from 'react-router-dom'
import { Badge, EmptyState, ErrorState, LoadingState, PageHeader } from '../components/ui.jsx'
import usePrivateRead from '../hooks/usePrivateRead.js'
import { protectedRequest } from '../services/auth.js'
import { concernLabels, money, readable } from '../services/risk.js'

const labels = { message: 'Message incident', audio: 'Audio incident', financial: 'Financial assessment' }
const emptySelection = { message: null, audio: null, financial: null }

function SourcePicker({ kind, value, onChange }) {
  const [cursor, setCursor] = useState(null)
  const selectId = useId()
  const isFinancial = kind === 'financial'
  const path = isFinancial ? '/risk/sources/financial?limit=20' : `/incidents?kind=${kind}&limit=20`
  const read = usePrivateRead(cursor ? `${path}&cursor=${encodeURIComponent(cursor)}` : path)
  const id = item => isFinancial ? item.assessmentId : item.id
  const title = item => isFinancial ? `${item.beneficiaryName} · ${money(item.amountMinor)}`
    : item.preview || labels[kind]
  const options = read.data?.items ?? []
  const choices = value && !options.some(item => id(item) === id(value)) ? [value, ...options] : options
  return <div className="risk-source-picker">
    <label htmlFor={selectId}>{labels[kind]}</label>
    <select id={selectId} value={value ? id(value) : ''} onChange={event => {
      onChange(choices.find(item => id(item) === event.target.value) ?? null)
    }}>
      <option value="">None selected</option>
      {choices.map(item => <option key={id(item)} value={id(item)}>
        {title(item)} · {new Date(item.createdAt).toLocaleDateString()}
      </option>)}
    </select>
    {read.loading && <LoadingState label={`Loading ${labels[kind].toLowerCase()} options…`} />}
    {read.error && <ErrorState retry={read.retry}>Could not load this evidence list.</ErrorState>}
    {read.data && !options.length && <p className="account-help">No saved records on this page.</p>}
    <div className="risk-actions">
      {cursor && <button type="button" className="secondary-action" onClick={() => setCursor(null)}>First page</button>}
      {read.data?.nextCursor && <button type="button" className="secondary-action" onClick={() => setCursor(read.data.nextCursor)}>More {kind} evidence</button>}
    </div>
  </div>
}

function History() {
  const [filters, setFilters] = useState({ concern: '', cursor: null })
  const query = new URLSearchParams({ limit: '10' })
  if (filters.concern) query.set('concern', filters.concern)
  if (filters.cursor) query.set('cursor', filters.cursor)
  const read = usePrivateRead(`/risk/assessments?${query}`)
  return <section className="account-panel risk-history">
    <div className="panel-heading">
      <h2>Assessment history</h2>
      <label>Concern filter
        <select value={filters.concern} onChange={event => setFilters({ concern: event.target.value, cursor: null })}>
          <option value="">All categories</option>
          {Object.entries(concernLabels).map(([key, title]) => <option key={key} value={key}>{title}</option>)}
        </select>
      </label>
    </div>
    {read.loading && <LoadingState label="Loading assessment history…" />}
    {read.error && <ErrorState retry={read.retry}>Could not load assessment history.</ErrorState>}
    {read.data && (read.data.items.length ? <ul className="recent-list">
      {read.data.items.map(item => <li key={item.id}><Link to={`/risk/${item.id}`}>
        <div><strong>{concernLabels[item.concern]}</strong>
          <span>{new Date(item.createdAt).toLocaleString()} · {item.modalities.map(readable).join(', ')}</span></div>
      </Link></li>)}
    </ul> : <EmptyState icon={ClipboardList} title="No matching combined assessments" />)}
    <div className="risk-actions">
      {filters.cursor && <button type="button" className="secondary-action" onClick={() => setFilters({ ...filters, cursor: null })}>First page</button>}
      {read.data?.nextCursor && <button type="button" className="secondary-action" onClick={() => setFilters({ ...filters, cursor: read.data.nextCursor })}>Next page</button>}
    </div>
  </section>
}

export default function RiskWorkspace() {
  const [selection, setSelection] = useState(emptySelection)
  const [step, setStep] = useState(0)
  const [pending, setPending] = useState(false)
  const [error, setError] = useState(null)
  const key = useRef(null)
  const heading = useRef(null)
  const availability = usePrivateRead('/risk/availability')
  const navigate = useNavigate()
  const reduced = useReducedMotion()
  const hasSelection = Object.values(selection).some(Boolean)

  useEffect(() => { if (step) heading.current?.focus() }, [step])

  function update(kind, item) {
    key.current = null
    setSelection(previous => ({ ...previous, [kind]: item }))
  }

  async function run() {
    if (pending || !hasSelection) return
    setPending(true)
    setError(null)
    const { message, audio, financial } = selection
    const others = [message?.id, audio?.id].filter(Boolean)
    const payload = financial
      ? { financialAssessmentId: financial.assessmentId, supportingIncidentIds: others }
      : { incidentId: others[0], supportingIncidentIds: others.slice(1) }
    key.current ??= crypto.randomUUID()
    try {
      const result = await protectedRequest('/risk/assessments', {
        method: 'POST', payload, idempotencyKey: key.current,
      })
      navigate(`/risk/${result.id}`)
    } catch (failure) {
      setError(failure)
    } finally {
      setPending(false)
    }
  }

  return <>
    <PageHeader title="Central risk assessment" icon={ShieldAlert}
      description="Combine saved message, audio and payment findings before acting."
      action={<button className="retry-button" type="button" disabled={pending}
        onClick={() => { key.current = null; setSelection(emptySelection); setError(null); setStep(1) }}>
        New assessment
      </button>} />
    {step > 0 && <motion.section key={step} className="account-panel risk-wizard"
      initial={reduced ? false : { opacity: 0, y: 8 }} animate={{ opacity: 1, y: 0 }}>
      {step === 1 ? <>
        <h2 tabIndex="-1" ref={heading}>1. Select saved evidence</h2>
        <p className="account-help">Select any available sources. One saved record is enough to start.</p>
        <div className="risk-source-grid">{Object.keys(labels).map(kind =>
          <SourcePicker key={kind} kind={kind} value={selection[kind]} onChange={item => update(kind, item)} />
        )}</div>
        {availability.error && <ErrorState retry={availability.retry}>Could not load capability status.</ErrorState>}
        {availability.data && <Badge>Video evidence {readable(availability.data.video).toLowerCase()}</Badge>}
        <button className="retry-button" type="button" disabled={!hasSelection} onClick={() => setStep(2)}>Review context</button>
      </> : <>
        <h2 tabIndex="-1" ref={heading}>2. Review financial context</h2>
        {selection.financial ? <dl className="risk-context">
          <div><dt>Beneficiary</dt><dd>{selection.financial.beneficiaryName}</dd></div>
          <div><dt>Simulated amount</dt><dd>{money(selection.financial.amountMinor)}</dd></div>
          <div><dt>Destination version</dt><dd>{selection.financial.destinationVersion}</dd></div>
        </dl> : <p>This assessment provides guidance without a linked simulated payment.</p>}
        <p className="account-help">The server checks the saved evidence and binds any payment context.</p>
        <h3>3. Run the combined assessment</h3>
        <div className="risk-actions">
          <button className="secondary-action" type="button" disabled={pending} onClick={() => setStep(1)}>Change evidence</button>
          <button className="retry-button" type="button" disabled={pending} onClick={run}>Analyze combined risk</button>
        </div>
        {pending && <LoadingState label="Evaluating saved evidence…" />}
        {error && <ErrorState>{error.status === 409 ? 'The saved details changed. Review your evidence and reassess.'
          : 'Could not save this assessment. Confirm the evidence is still available and try again.'}</ErrorState>}
      </>}
    </motion.section>}
    <History />
  </>
}
