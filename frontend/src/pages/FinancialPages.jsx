import { useRef, useState } from 'react'
import { Link, useParams, useSearchParams } from 'react-router-dom'
import usePrivateRead from '../hooks/usePrivateRead.js'
import { protectedRequest } from '../services/auth.js'
import ReportDownloadButton from '../components/ReportDownloadButton.jsx'

const METHOD_LABELS = {
  simulated_transfer: 'Simulated bank transfer', simulated_upi: 'Simulated UPI', simulated_qr: 'Simulated QR payment',
}
const STATES = { paused: 'Paused for review', ready_for_review: 'Ready for manual review', restricted: 'Restricted', cancelled: 'Cancelled', completed: 'Completed simulation' }
const FINDING_STATES = { detected: 'Detected', not_detected: 'Not detected', not_evaluated: 'Not evaluated', insufficient_history: 'Insufficient history', inconclusive: 'Inconclusive' }
const amountPattern = /^(?:[0-9]{1,9}|[0-9]{1,3}(?:,[0-9]{3}){1,3}|[0-9]{1,2}(?:,[0-9]{2}){1,3},[0-9]{3})(?:\.[0-9]{1,2})?$/

function decimalAmount(minor) {
  const digits = String(minor).padStart(3, '0')
  return `${digits.slice(0, -2)}.${digits.slice(-2)}`
}

function money(minor) { return `₹${decimalAmount(minor)}` }

function validAmount(value) {
  if (!amountPattern.test(value)) return false
  const [whole, fractional = ''] = value.replaceAll(',', '').split('.')
  const minor = BigInt(whole) * 100n + BigInt(fractional.padEnd(2, '0'))
  return minor > 0n && minor <= 100000000n
}

function financeError(error) {
  if (error.status === 401 && error.message !== 'invalid_credentials') return 'Your session ended. Please sign in again.'
  if (error.message === 'invalid_credentials') return 'Check your password and try again.'
  if (error.message === 'reauthentication_required') return 'Confirm your password to cancel this request.'
  if (error.message === 'credential_disclosure') return 'A credential request restricts this simulation. Keep codes and passwords private.'
  if (error.message === 'duplicate_recipient') return 'A recipient already uses that simulator destination.'
  if (error.status === 404) return 'This record is unavailable.'
  if (error.status === 409) return 'The saved details changed or the request already exists. Reload and review before continuing.'
  if (error.status === 422) return 'Check the amount, fictional recipient fields, and confirmation.'
  if (error.status === 429) return 'The request limit was reached. Try again shortly.'
  return 'The service could not complete the request. Check the local services and retry.'
}

function ErrorNotice({ error }) {
  return <p className="account-error" role="alert">{financeError(error)}</p>
}

function SimulationNotice() {
  return <p className="simulation-notice">SIMULATION ONLY — No real money is transferred.</p>
}

function MethodOptions() {
  return Object.entries(METHOD_LABELS).map(([key, value]) => <option key={key} value={key}>{value}</option>)
}

function RecipientFields({ editing }) {
  return (
    <>
      <label>Recipient name<input name="name" defaultValue={editing?.displayName} required maxLength={60} /></label>
      <label>{editing ? 'New simulator reference, if changing' : 'Simulator reference'}
        <input name="reference" required={!editing} maxLength={38} placeholder="sim-demo-shop" aria-describedby="simulator-reference-help" />
      </label>
      <p className="account-help" id="simulator-reference-help">Use a fictional sim- reference made of letters, such as sim-demo-shop.</p>
      <label>Payment method<select name="method" defaultValue={editing?.method ?? 'simulated_transfer'}><MethodOptions /></select></label>
    </>
  )
}

function Findings({ findings }) {
  return (
    <ul className="finding-list">
      {findings.map((item) => <li key={item.code}>
        <strong>{item.title}</strong><span className="finding-level">{FINDING_STATES[item.status] ?? item.status}</span>
        <p>{item.reason}</p>
        {typeof item.evidence.completedCount === 'number' && <p className="account-help">Eligible completions {item.evidence.completedCount}</p>}
        {item.evidence.medianInr && <p className="account-help">Historical median ₹{item.evidence.medianInr}</p>}
        {typeof item.evidence.matchCount === 'number' && <p className="account-help">Matching requests {item.evidence.matchCount} · {item.evidence.windowMinutes} minutes</p>}
        {typeof item.evidence.requestCount === 'number' && <p className="account-help">Prior requests {item.evidence.requestCount} · {item.evidence.windowMinutes} minutes</p>}
        {item.evidence.extractedAmountMinor != null && <p className="account-help">Message {money(item.evidence.extractedAmountMinor)} · Confirmed {money(item.evidence.confirmedAmountMinor)}</p>}
        {item.evidence.codes?.length > 0 && <p className="account-help">{item.evidence.codes.join(', ')}</p>}
      </li>)}
    </ul>
  )
}

function AssessmentResult({ data }) {
  const result = data.latestAnalysis
  return (
    <article className="account-panel">
      <h2>Financial findings</h2>
      <p><strong>{STATES[result.provisionalStatus]}</strong> · {money(result.payment.amountMinor)} · {result.payment.beneficiaryName}</p>
      <p className="account-help">Evidence coverage {result.coverage}. Verify payment details independently.</p>
      <ReportDownloadButton incident={{ ...data, kind: 'financial' }} />
      <Link to={`/ai-assistant?incident=${encodeURIComponent(data.id)}`}>Explain these findings</Link>
      {result.messageModel && <p className="account-help">SMS spam model {result.messageModel.label ?? FINDING_STATES[result.messageModel.status] ?? result.messageModel.status}. Message findings and financial rules determine the review state.</p>}
      {result.credentialRestricted && <p className="account-error" role="alert">Credential disclosure restricts request creation. Keep your codes and passwords private.</p>}
      <Findings findings={result.findings} />
      <ul className="finding-list">{result.recommendations.map((tip) => <li key={tip}>{tip}</li>)}</ul>
    </article>
  )
}

export function FinancialPage() {
  const [search] = useSearchParams()
  const [source, setSource] = useState(search.get('incident') ?? '')
  const [recipient, setRecipient] = useState(search.get('recipient') ?? '')
  const [amount, setAmount] = useState('')
  const [confirmed, setConfirmed] = useState(false)
  const [assessment, setAssessment] = useState(null)
  const [record, setRecord] = useState(null)
  const [error, setError] = useState(null)
  const [busy, setBusy] = useState(false)
  const inFlight = useRef(false)
  const key = useRef(null)
  const incidents = usePrivateRead('/incidents?limit=50')
  const recipients = usePrivateRead('/beneficiaries?status=active&limit=50')
  const detail = usePrivateRead(source ? `/incidents/${encodeURIComponent(source)}` : null)
  const selectedOutsideList = recipient && recipient !== 'new' && recipients.data
    && !recipients.data.items.some((item) => item.id === recipient)
  const carriedRecipient = usePrivateRead(selectedOutsideList ? `/beneficiaries/${encodeURIComponent(recipient)}` : null)
  const linkedAnalysis = detail.data?.kind === 'audio' ? detail.data.latestAnalysis.textAnalysis : detail.data?.latestAnalysis
  const candidates = linkedAnalysis?.amounts ?? []

  function invalidate() { setAssessment(null); setRecord(null); setError(null); key.current = null }

  async function assess(event) {
    event.preventDefault()
    if (inFlight.current || !validAmount(amount) || !recipient || (source && (!confirmed || !detail.data))) return
    const data = new FormData(event.currentTarget)
    const selector = recipient === 'new' ? { newRecipient: {
      displayName: data.get('name'), recipientReference: data.get('reference'), method: data.get('method'),
    } } : { beneficiaryId: recipient }
    invalidate()
    inFlight.current = true
    setBusy(true)
    try {
      const saved = await protectedRequest('/financial/assessments', { method: 'POST', payload: {
        amount, currency: 'INR', purpose: data.get('purpose'), ...selector,
        ...(source ? { sourceIncidentId: source, confirmIncidentDetails: confirmed } : {}),
      } })
      setAssessment(saved)
      if (recipient === 'new') {
        setRecipient(saved.latestAnalysis.payment.beneficiaryId)
        recipients.retry()
      }
    } catch (issue) { setError(issue) } finally { inFlight.current = false; setBusy(false) }
  }

  async function createRequest() {
    if (inFlight.current || !assessment || assessment.latestAnalysis.credentialRestricted) return
    inFlight.current = true
    setBusy(true)
    setError(null)
    key.current ??= crypto.randomUUID()
    try {
      setRecord(await protectedRequest('/simulated-transactions', { method: 'POST', idempotencyKey: key.current,
        payload: { incidentId: assessment.id, assessmentId: assessment.latestAnalysis.id } }))
    } catch (issue) { setError(issue) } finally { inFlight.current = false; setBusy(false) }
  }

  return (
    <div className="finance-container">
      <section className="account-panel">
        <h1>Financial assessment</h1><SimulationNotice />
        <p className="account-help">Review payment wording, the intended recipient, and your recorded simulator history.</p>
        <form className="account-form" onSubmit={assess} onChange={(event) => {
          if (event.target.type !== 'checkbox') setConfirmed(false)
          invalidate()
        }}>
          <fieldset className="account-form" disabled={busy}>
            <label>Linked incident<select value={source} onChange={(event) => { setSource(event.target.value); setConfirmed(false) }}>
              <option value="">Continue without a linked incident</option>
              {source && !incidents.data?.items.some((item) => item.id === source) && <option value={source}>Selected saved incident</option>}
              {incidents.data?.items.map((item) => <option key={item.id} value={item.id}>{item.preview} · {new Date(item.createdAt).toLocaleDateString()}</option>)}
            </select></label>
            {incidents.loading && <p role="status">Loading saved incidents…</p>}
            {incidents.error && <ErrorNotice error={incidents.error} />}
            {source && detail.loading && <p role="status">Loading linked incident…</p>}
            {source && detail.error && <ErrorNotice error={detail.error} />}
            {detail.data && <div className="result-section">
              <p>Saved findings {linkedAnalysis?.signals.map((item) => item.title).join(', ') || 'None recorded'}</p>
              {candidates.map((item) => <button className="secondary-action" type="button" key={item.amountMinor} onClick={() => {
                setAmount(decimalAmount(item.amountMinor)); setConfirmed(false); invalidate()
              }}>Use extracted {money(item.amountMinor)}</button>)}
              {linkedAnalysis?.amountAmbiguous && <p>Choose or enter the intended amount.</p>}
            </div>}
            <label>Beneficiary<select value={recipient} required onChange={(event) => { setRecipient(event.target.value); setConfirmed(false) }}>
              <option value="">Select a simulator recipient</option><option value="new">Enter a new simulator recipient</option>
              {recipient && recipient !== 'new' && !recipients.data?.items.some((item) => item.id === recipient) && <option value={recipient}>{carriedRecipient.data?.displayName ?? 'Selected saved recipient'}</option>}
              {recipients.data?.items.map((item) => <option key={item.id} value={item.id}>{item.displayName} · {item.referenceHint}</option>)}
            </select></label>
            <Link to="/beneficiaries">Browse all simulator recipients</Link>
            {recipients.loading && <p role="status">Loading beneficiaries…</p>}
            {recipients.error && <ErrorNotice error={recipients.error} />}
            {recipient === 'new' && <RecipientFields />}
            <label>Amount in INR<input inputMode="decimal" value={amount} maxLength={24} required onChange={(event) => { setAmount(event.target.value); setConfirmed(false) }} /></label>
            {amount && !validAmount(amount) && <p className="account-error">Enter ₹0.01 to ₹10,00,000 with up to two decimal places.</p>}
            <label>Payment purpose<select name="purpose" defaultValue="other">
              {['invoice', 'household', 'education', 'medical', 'refund', 'other'].map((value) => <option key={value} value={value}>{value}</option>)}
            </select></label>
            {source && <label className="finance-checkbox"><input type="checkbox" checked={confirmed} onChange={(event) => setConfirmed(event.target.checked)} />I confirm this amount and the intended recipient.</label>}
            <button type="submit" className="retry-button" disabled={!validAmount(amount) || !recipient || (source && (!detail.data || !confirmed))}>Assess payment</button>
          </fieldset>
        </form>
        {busy && <p role="status">Working with the local service…</p>}
        {error && <ErrorNotice error={error} />}
      </section>
      {assessment && <><AssessmentResult data={assessment} />
        {!assessment.latestAnalysis.credentialRestricted && <section className="account-panel"><button type="button" className="retry-button" disabled={busy} onClick={createRequest}>{record ? 'Retry request with same key' : 'Record simulated request'}</button>
          {record && <p role="status"><Link to={`/simulations/${record.id}`}>{STATES[record.state]}</Link>{record.replayed ? ' · Existing request returned' : ' · Request recorded'}</p>}
        </section>}
      </>}
    </div>
  )
}

export function FinancialAssessmentPage() {
  const { id } = useParams()
  const read = usePrivateRead(`/financial/assessments/${encodeURIComponent(id)}`)
  if (read.loading) return <p role="status">Loading financial assessment…</p>
  if (read.error) return <ErrorNotice error={read.error} />
  return <div className="finance-container"><SimulationNotice /><AssessmentResult data={read.data} /></div>
}

function PageForward({ cursor, data, setCursor }) {
  return <nav className="account-links" aria-label="List pages">
    {cursor && <button type="button" className="secondary-action" onClick={() => setCursor(null)}>First page</button>}
    {data?.nextCursor && <button type="button" className="secondary-action" onClick={() => setCursor(data.nextCursor)}>Next page</button>}
  </nav>
}

export function BeneficiariesPage() {
  const [cursor, setCursor] = useState(null)
  const [status, setStatus] = useState('active')
  const [editing, setEditing] = useState(null)
  const [archiving, setArchiving] = useState(null)
  const [busy, setBusy] = useState(false)
  const [notice, setNotice] = useState(null)
  const read = usePrivateRead(`/beneficiaries?${new URLSearchParams({ status, ...(cursor ? { cursor } : {}) })}`)

  async function change(event) {
    event.preventDefault()
    if (busy) return
    const form = event.currentTarget
    const data = new FormData(form)
    const reference = data.get('reference')
    const payload = { displayName: data.get('name'), method: data.get('method'),
      ...(reference ? { recipientReference: reference } : {}),
      ...(editing ? { expectedVersion: editing.version } : {}) }
    setBusy(true)
    setNotice(null)
    try {
      if (archiving) {
        await protectedRequest(`/beneficiaries/${archiving.id}?expectedVersion=${archiving.version}`, { method: 'DELETE' })
      } else {
        await protectedRequest(editing ? `/beneficiaries/${editing.id}` : '/beneficiaries',
          { method: editing ? 'PATCH' : 'POST', payload })
      }
      form.reset()
      setNotice({ text: archiving ? 'Recipient archived.' : 'Recipient saved.' })
      setEditing(null)
      setArchiving(null)
      setCursor(null)
      read.retry()
    } catch (error) { setNotice({ error }) } finally { setBusy(false) }
  }

  return <div className="finance-container">
    <section className="account-panel">
      <h1>Beneficiaries</h1><SimulationNotice />
      <p className="account-help">Use fictional recipient names and references such as sim-demo-shop.</p>
      {archiving ? <form onSubmit={change} className="account-form">
        <p>Archive {archiving.displayName}?</p>
        <button type="submit" disabled={busy} className="retry-button">Confirm archive</button>
        <button type="button" disabled={busy} className="secondary-action" onClick={() => setArchiving(null)}>Keep recipient</button>
      </form> : <form key={editing?.id ?? 'new'} onSubmit={change} className="account-form">
        <h2>{editing ? 'Edit simulator recipient' : 'Add simulator recipient'}</h2>
        <fieldset disabled={busy} className="account-form"><RecipientFields editing={editing} />
          <button type="submit" className="retry-button">Save recipient</button>
          {editing && <button type="button" className="secondary-action" onClick={() => setEditing(null)}>Discard changes</button>}
        </fieldset>
      </form>}
      {notice?.error && <ErrorNotice error={notice.error} />}
      {notice?.text && <p role="status">{notice.text}</p>}
    </section>
    <section className="account-panel">
      <div className="account-form"><label>Recipient status<select value={status} onChange={(event) => { setStatus(event.target.value); setCursor(null) }}>
        <option value="active">Active</option><option value="archived">Archived</option>
      </select></label></div>
      {read.loading && <p role="status">Loading beneficiaries…</p>}
      {read.error && <><ErrorNotice error={read.error} /><button type="button" className="secondary-action" onClick={read.retry}>Reload beneficiaries</button></>}
      {read.data?.items.length === 0 && <p>No {status} simulator recipients.</p>}
      <ul className="finding-list">{read.data?.items.map((item) => <li key={item.id}>
        <strong>{item.displayName}</strong><p>{METHOD_LABELS[item.method]} · {item.referenceHint}</p>
        <p className="account-help">Added {new Date(item.createdAt).toLocaleDateString()} · {item.completedCount} eligible completions · {item.historyStatus === 'prior_completed' ? 'Prior recorded history' : 'Unfamiliar'}</p>
        {item.status === 'active' && <div className="account-links">
          <Link to={`/financial?recipient=${item.id}`}>Assess a payment to {item.displayName}</Link>
          <button type="button" className="secondary-action" disabled={busy} onClick={() => { setEditing(item); setArchiving(null); setNotice(null) }}>Edit {item.displayName}</button>
          <button type="button" className="secondary-action" disabled={busy} onClick={() => { setEditing(null); setArchiving(item); setNotice(null) }}>Archive {item.displayName}</button>
        </div>}
      </li>)}</ul>
      <PageForward cursor={cursor} data={read.data} setCursor={setCursor} />
    </section>
  </div>
}

export function SimulationHistoryPage() {
  const [cursor, setCursor] = useState(null)
  const [filters, setFilters] = useState({})
  const recipients = usePrivateRead('/beneficiaries?limit=50')
  const read = usePrivateRead(`/simulated-transactions?${new URLSearchParams({ ...filters, ...(cursor ? { cursor } : {}) })}`)
  function filter(event) {
    event.preventDefault()
    setFilters(Object.fromEntries([...new FormData(event.currentTarget)].filter(([, value]) => value)))
    setCursor(null)
  }

  return <div className="finance-container"><section className="account-panel">
    <h1>Simulated transaction history</h1><SimulationNotice />
    <form className="account-form" onSubmit={filter}>
      <label>Review state<select name="state"><option value="">All states</option>
        {['paused', 'ready_for_review', 'cancelled', 'completed'].map((value) => <option key={value} value={value}>{STATES[value]}</option>)}
      </select></label>
      <label>Beneficiary<select name="beneficiaryId"><option value="">All recipients</option>
        {recipients.data?.items.map((item) => <option key={item.id} value={item.id}>{item.displayName} · {item.referenceHint}</option>)}
      </select></label>
      {recipients.error && <ErrorNotice error={recipients.error} />}
      <div className="finance-dates">
        <label>Created from (UTC)<input name="fromDate" type="date" /></label>
        <label>Created before (UTC)<input name="toDate" type="date" /></label>
      </div>
      <button className="secondary-action" type="submit">Apply filters</button>
    </form>
    {read.loading && <p role="status">Loading simulated transactions…</p>}
    {read.error && <><ErrorNotice error={read.error} /><button type="button" className="secondary-action" onClick={read.retry}>Reload history</button></>}
    {read.data?.items.length === 0 && <p>No simulated payment requests match this view.</p>}
    <ul className="finding-list">{read.data?.items.map((item) => <li key={item.id}>
      <Link to={`/simulations/${item.id}`}>{item.beneficiaryName} · {money(item.amountMinor)}</Link>
      <p>{STATES[item.state]} · {new Date(item.createdAt).toLocaleString()}</p>
    </li>)}</ul>
    <PageForward cursor={cursor} data={read.data} setCursor={setCursor} />
  </section></div>
}

export function SimulationDetailPage() {
  const { id } = useParams()
  const path = `/simulated-transactions/${encodeURIComponent(id)}`
  const read = usePrivateRead(path)
  const verifications = usePrivateRead(`/verifications?transactionId=${encodeURIComponent(id)}&purpose=incident&limit=10`)
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState(null)
  const data = read.data

  async function review(decision, event) {
    event.preventDefault()
    if (busy || !data) return
    const form = event.currentTarget.closest('form')
    if (!form?.reportValidity()) return
    const password = new FormData(form).get('password')
    form.reset()
    setBusy(true)
    setError(null)
    try {
      await protectedRequest('/auth/reauthenticate', { method: 'POST', payload: { password } })
      await protectedRequest(`${path}/review`, { method: 'POST', payload: { decision, expectedVersion: data.stateVersion } })
      read.retry()
      verifications.retry()
    } catch (issue) { setError(issue) } finally { setBusy(false) }
  }

  return <div className="finance-container"><section className="account-panel">
    <h1>Simulated payment request</h1><SimulationNotice />
    {read.loading && <p role="status">Loading payment request…</p>}
    {read.error && <><ErrorNotice error={read.error} /><button type="button" className="secondary-action" onClick={read.retry}>Reload request</button></>}
    {data && <>
      <p role="status"><strong>{STATES[data.state]}</strong></p>
      <dl className="finance-summary">
        <div><dt>Amount</dt><dd>{money(data.amountMinor)}</dd></div>
        <div><dt>Recipient</dt><dd>{data.beneficiaryName} · {data.referenceHint}</dd></div>
        <div><dt>Method and purpose</dt><dd>{METHOD_LABELS[data.method]} · {data.purpose}</dd></div>
        <div><dt>Recorded</dt><dd>{new Date(data.createdAt).toLocaleString()}</dd></div>
        <div><dt>Assessment valid until</dt><dd>{new Date(data.assessmentValidUntil).toLocaleString()}</dd></div>
        <div><dt>Snapshot fingerprint</dt><dd className="snapshot-digest">{data.snapshotDigest}</dd></div>
      </dl>
      <Link to={`/financial/assessments/${data.assessmentId}`}>Open saved assessment</Link>
      {data.state === 'paused' && <aside className="safety-note">
        <p>This request is still paused. Create or refresh its central risk assessment, then request an eligible contact’s independent review.</p>
        <Link to="/risk">Open central risk assessment</Link>
        <Link to={`/verifications?transactionId=${encodeURIComponent(data.id)}`}>Open contact verification</Link>
      </aside>}
      <h2>Review findings</h2><Findings findings={data.findings} />
      <section className="account-panel">
        <h2>Contact verification history</h2>
        {verifications.loading && <p role="status">Loading verification history…</p>}
        {verifications.data?.items.length === 0 && <p>No contact verification is recorded for this request.</p>}
        <ul className="finding-list">{verifications.data?.items.map((item) => <li key={item.id}>
          <strong>{item.status}</strong><p>{item.deliveryStatus} · expires {new Date(item.expiresAt).toLocaleString()}</p>
        </li>)}</ul>
        {verifications.error && <p>Verification history is unavailable.</p>}
      </section>
      {['paused', 'ready_for_review'].includes(data.state) && <form className="account-form">
        <h2>Make a separate owner decision</h2>
        <label>Confirm your password<input name="password" type="password" autoComplete="current-password" required /></label>
        <div className="account-links">
          <button type="button" className="retry-button" disabled={busy} onClick={(event) => review('complete', event)}>{busy ? 'Saving…' : 'Complete simulated request'}</button>
          <button type="button" className="secondary-action" disabled={busy} onClick={(event) => review('cancel', event)}>Cancel request</button>
        </div>
        {data.state === 'paused' && <p className="account-help">Completion stays blocked until current policy and required independent contact verification pass. This action records a simulated completion only.</p>}
      </form>}
    </>}
    {error && <ErrorNotice error={error} />}
  </section></div>
}
