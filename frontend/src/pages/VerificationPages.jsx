import { useEffect, useRef, useState } from 'react'
import { Link, useParams, useSearchParams } from 'react-router-dom'
import { ErrorState } from '../components/ui.jsx'
import { protectedRequest } from '../services/auth.js'
import usePrivateRead from '../hooks/usePrivateRead.js'
import { loadDemoInbox, previewVerification, respondToEnrollment, respondToIncident } from '../services/verification.js'
import { reportDate, verificationEventTitle } from '../services/reportPresentation.js'

const destinations = [1, 2, 3, 4].map((number) => `contact-0${number}@demo.invalid`)
const labels = { pending: 'Waiting for a contact response', confirmed: 'Response recorded', denied: 'Declined', expired: 'Expired', revoked: 'Revoked' }
const deliveryLabels = {
  demo_available: 'Available in the synthetic inbox',
  accepted: 'Accepted by Resend; mailbox arrival is not confirmed',
  sent: 'Sent by Resend; mailbox arrival is not confirmed',
  delivered: 'Accepted by the recipient mail server; mailbox arrival is not confirmed',
  delayed: 'Delivery delayed by the mail server',
  bounced: 'Bounced by the recipient mail server',
  complained: 'Recipient reported the message',
  failed: 'Delivery failed',
  unavailable: 'Delivery unavailable',
  unknown: 'Provider outcome unknown',
}

function VerificationError({ error }) {
  const message = error?.message === 'reauthentication_required'
    ? 'Confirm your password again, then retry.'
    : error?.message === 'contact_not_eligible'
      ? 'This contact had not completed the 24-hour cooling period before the assessment.'
      : error?.message === 'current_independent_assessment_required'
        ? 'Create a current central risk assessment for this saved financial assessment first.'
        : 'The service could not complete this verification. Reload the records and retry.'
  return <ErrorState>{message}</ErrorState>
}

async function reauthenticate(password) {
  await protectedRequest('/auth/reauthenticate', { method: 'POST', payload: { password } })
}

export function ContactsPage() {
  const read = usePrivateRead('/contacts?limit=50')
  const [error, setError] = useState(null)
  const [busy, setBusy] = useState(false)
  const [notice, setNotice] = useState('')
  const [replacing, setReplacing] = useState(null)

  async function add(event) {
    event.preventDefault()
    if (busy) return
    const form = event.currentTarget
    const data = new FormData(form)
    const payload = {
      displayName: data.get('displayName'),
      channel: 'email',
      destination: data.get('destination'),
      invitationAuthorized: data.get('invitationAuthorized') === 'on',
      ...(replacing ? { expectedVersion: replacing.version } : {}),
    }
    const password = data.get('password')
    setBusy(true); setError(null); setNotice('')
    try {
      await reauthenticate(password)
      const result = await protectedRequest(
        replacing ? `/contacts/${encodeURIComponent(replacing.id)}/replacement` : '/contacts',
        { method: 'POST', payload },
      )
      form.reset()
      setReplacing(null)
      setNotice(result.transportMode === 'email'
        ? 'Resend accepted the invitation. Check its delivery events separately; acceptance does not confirm mailbox arrival. Contact eligibility starts only after explicit consent and a 24-hour cooling period.'
        : 'The invitation is available in the isolated synthetic inbox. The contact must explicitly consent; eligibility starts after 24 hours.')
      read.retry()
    } catch (issue) { setError(issue) } finally { setBusy(false) }
  }

  async function revoke(contact) {
    const form = document.querySelector('[data-contact-reauth]')
    if (!form?.reportValidity()) return
    const password = new FormData(form).get('password')
    setBusy(true); setError(null); setNotice('')
    try {
      await reauthenticate(password)
      await protectedRequest(`/contacts/${encodeURIComponent(contact.id)}`, {
        method: 'DELETE', headers: { 'If-Match': String(contact.version) },
      })
      setNotice(`${contact.displayName} was revoked. Pending links were invalidated.`)
      read.retry()
    } catch (issue) { setError(issue) } finally { setBusy(false) }
  }

  return <div className="finance-container">
    <section className="account-panel">
      <h1>Trusted contacts</h1>
      <p>{read.data?.transportMode === 'email'
        ? 'A live invitation is sent only after you confirm that the contact has agreed to receive it. Email access records channel possession; it does not independently prove identity.'
        : 'The synthetic inbox does not send email or verify a real person’s identity.'}</p>
      <p className="account-help">Contact details are encrypted at rest. The backend selects the configured delivery mode; demo mode accepts only assigned synthetic destinations.</p>
      {['demo', 'email'].includes(read.data?.transportMode) && <form className="account-form" onSubmit={add}>
        <h2>{replacing ? `Replace ${replacing.displayName}` : 'Enroll a contact'}</h2>
        {replacing && <p>A replacement revokes the current contact and starts a new consent request. Choose a different assigned synthetic inbox.</p>}
        <label>Contact display name<input name="displayName" maxLength="60" autoComplete="off" required /></label>
        {read.data?.transportMode === 'demo'
          ? <label>Assigned demo destination<select name="destination" required defaultValue="">
            <option value="" disabled>Choose a synthetic inbox</option>
            {destinations.map((address) => <option key={address} value={address}>{address}</option>)}
          </select></label>
          : <>
            <label>Contact email<input name="destination" type="email" maxLength="254" autoComplete="email" required /></label>
            <label className="settings-toggle"><input name="invitationAuthorized" type="checkbox" required />
              The contact has already agreed to receive this invitation.</label>
          </>}
        <label>Confirm your password<input name="password" type="password" autoComplete="current-password" required /></label>
        <button className="retry-button" disabled={busy}>{busy ? 'Submitting…' : read.data?.transportMode === 'email' ? 'Send consent invitation' : 'Add to demo inbox'}</button>
        {replacing && <button className="secondary-action" type="button" disabled={busy} onClick={() => setReplacing(null)}>Cancel replacement</button>}
      </form>}
      {read.data && !['demo', 'email'].includes(read.data.transportMode) && <ErrorState>Trusted-contact delivery is unavailable. Configure the isolated demo transport or the fully verified Resend setup.</ErrorState>}
      {read.data?.transportMode === 'demo' && <p className="account-help"><Link to="/demo-inbox">Open the separate demo inbox</Link> to view a synthetic invitation.</p>}
      {notice && <p role="status">{notice}</p>}
      {error && <VerificationError error={error} />}
    </section>
    <section className="account-panel">
      <h2>Enrolled contacts</h2>
      {read.loading && <p role="status">Loading contacts…</p>}
      {read.error && <><ErrorState>Could not load contacts.</ErrorState><button className="secondary-action" onClick={read.retry}>Reload</button></>}
      {!read.loading && read.data?.items.length === 0 && <p>No contacts have been enrolled.</p>}
      <ul className="finding-list">{read.data?.items.map((contact) => <li key={contact.id}>
        <strong>{contact.displayName}</strong><p>{contact.destinationHint} · {contact.status} · {contact.transportMode === 'email' ? 'email channel' : 'synthetic demo'}</p>
        {contact.notificationStatus && <p className="account-help">Latest contact notice: {deliveryLabels[contact.notificationStatus] ?? contact.notificationStatus}</p>}
        {contact.ownerNotificationStatus && <p className="account-help">Owner notice: {deliveryLabels[contact.ownerNotificationStatus] ?? contact.ownerNotificationStatus}</p>}
        {contact.status === 'active' && <p className="account-help">Eligible after {new Date(contact.eligibleAfter).toLocaleString()} · consent version {contact.consentVersion}</p>}
        {['pending', 'active'].includes(contact.status) && <div className="account-links">
          <button className="secondary-action" type="button" disabled={busy} onClick={() => { setReplacing(contact); setError(null) }}>Replace {contact.displayName}</button>
          <button className="secondary-action" type="button" disabled={busy} onClick={() => revoke(contact)}>Revoke {contact.displayName}</button>
        </div>}
      </li>)}</ul>
      {read.data?.items.some((item) => ['pending', 'active'].includes(item.status)) && <form data-contact-reauth className="account-form">
        <label>Password for contact changes<input name="password" type="password" autoComplete="current-password" /></label>
      </form>}
    </section>
  </div>
}

export function VerificationCenterPage() {
  const [search] = useSearchParams()
  const [transactionId, setTransactionId] = useState(search.get('transactionId') ?? '')
  const [contactId, setContactId] = useState('')
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState(null)
  const [notice, setNotice] = useState('')
  const contacts = usePrivateRead('/contacts?limit=50')
  const payments = usePrivateRead('/simulated-transactions?state=paused&limit=50')
  const records = usePrivateRead('/verifications?limit=50')

  async function start(event) {
    event.preventDefault()
    if (busy) return
    const form = event.currentTarget
    const data = new FormData(form)
    const payment = payments.data?.items.find((item) => item.id === transactionId)
    const contact = contacts.data?.items.find((item) => item.id === contactId)
    if (!payment || !contact) return
    setBusy(true); setError(null); setNotice('')
    try {
      await reauthenticate(data.get('password'))
      const result = await protectedRequest(`/simulated-transactions/${encodeURIComponent(payment.id)}/verifications`, {
        method: 'POST',
        idempotencyKey: crypto.randomUUID(),
        payload: { contactId, expectedContactVersion: contact.version, expectedTransactionVersion: payment.stateVersion },
      })
      setNotice(result.transport === 'email'
        ? 'Resend accepted the review request. Delivery events and contact response are tracked separately; the payment remains paused.'
        : 'The request is available in the contact’s isolated demo inbox. The payment remains paused.')
      records.retry()
      form.reset()
    } catch (issue) { setError(issue) } finally { setBusy(false) }
  }

  return <div className="finance-container">
    <section className="account-panel">
      <h1>Independent verification</h1>
      <p>Ask an eligible, previously enrolled contact to review the exact saved simulated request. Their response never completes it.</p>
      <form className="account-form" onSubmit={start}>
        <label>Paused simulated request<select value={transactionId} onChange={(event) => setTransactionId(event.target.value)} required>
          <option value="">Select a paused request</option>
          {payments.data?.items.map((item) => <option key={item.id} value={item.id}>{item.beneficiaryName} · ₹{(item.amountMinor / 100).toFixed(2)} · {new Date(item.createdAt).toLocaleString()}</option>)}
        </select></label>
        <label>Consented contact<select value={contactId} onChange={(event) => setContactId(event.target.value)} required>
          <option value="">Select a contact</option>
          {contacts.data?.items.filter((item) => item.status === 'active').map((item) => <option key={item.id} value={item.id}>{item.displayName} · eligible after {new Date(item.eligibleAfter).toLocaleDateString()}</option>)}
        </select></label>
        <label>Confirm your password<input name="password" type="password" autoComplete="current-password" required /></label>
        <button className="retry-button" disabled={busy || !payments.data?.items.length || !contacts.data?.items.some((item) => item.status === 'active')}>{busy ? 'Starting…' : contacts.data?.transportMode === 'email' ? 'Send review request' : 'Send demo verification request'}</button>
      </form>
      <p className="account-help">Requests expire within 15 minutes. Contact enrollment cools for 24 hours before an assessment. The backend checks both dates.</p>
      <p><Link to="/contacts">Manage trusted contacts</Link>{contacts.data?.transportMode === 'demo' && <> · <Link to="/demo-inbox">Open the demo inbox</Link></>}</p>
      {notice && <p role="status">{notice}</p>}
      {error && <VerificationError error={error} />}
      {(payments.error || contacts.error) && <ErrorState>Could not load the current requests or contacts. Refresh the records before continuing.</ErrorState>}
    </section>
    <section className="account-panel">
      <h2>Verification history</h2>
      {records.loading && <p role="status">Loading verification history…</p>}
      {records.data?.items.length === 0 && <p>No verification requests have been recorded.</p>}
      <ul className="finding-list">{records.data?.items.map((item) => <li key={item.id}>
        <strong>{item.purpose === 'enrollment' ? 'Contact enrollment' : 'Simulated request check'}</strong>
        <p>{labels[item.status] ?? item.status} · {deliveryLabels[item.deliveryStatus] ?? item.deliveryStatus}</p>
        {item.deliveryEventStatus && <p className="account-help">Resend event: {deliveryLabels[item.deliveryEventStatus] ?? item.deliveryEventStatus}</p>}
        {Object.entries(item.notifications ?? {}).map(([kind, notice]) => <p className="account-help" key={kind}>{kind === 'owner' ? 'Owner notice' : 'Contact notice'}: {deliveryLabels[notice.eventStatus ?? notice.status] ?? notice.eventStatus ?? notice.status}</p>)}
        {item.transactionId && <Link to={`/simulations/${item.transactionId}`}>Open simulated request</Link>}
        <p><Link to={`/verifications/${item.id}`}>View persisted event timeline and report</Link></p>
        <p className="account-help">Expires {new Date(item.expiresAt).toLocaleString()} · {item.simulation ? 'Simulation only' : ''}</p>
      </li>)}</ul>
      {records.error && <ErrorState>Could not load verification history.</ErrorState>}
    </section>
  </div>
}

export function VerificationTimelinePage() {
  const { id } = useParams()
  const validId = /^[a-f0-9]{24}$/.test(id ?? '')
  const record = usePrivateRead(validId ? `/verifications/${encodeURIComponent(id)}` : null)

  if (!validId || record.error || (!record.loading && !record.data)) {
    return <div className="finance-container"><ErrorState>This verification record is unavailable.</ErrorState></div>
  }
  if (record.loading) return <div className="finance-container"><p role="status">Loading verification events…</p></div>

  return <div className="finance-container">
    <section className="account-panel">
      <h1>Verification event timeline</h1>
      <p>{record.data.purpose === 'enrollment' ? 'Contact enrollment' : 'Simulated request review'} · {labels[record.data.status] ?? record.data.status}</p>
      <p>This timeline contains retained database audit events. It does not infer steps from the current status.</p>
      <p><Link to={`/verifications/${record.data.id}/report`}>Open professional report · JSON or Print / Save as PDF</Link></p>
      {record.data.transactionId && <p><Link to={`/simulations/${record.data.transactionId}`}>Review the linked simulated request</Link></p>}
      {record.data.timeline.length === 0
        ? <p>No persisted audit events are available for this verification.</p>
        : <ol className="finding-list">
          {record.data.timeline.map(event => <li key={event.id}>
            <strong>{verificationEventTitle(event.event)}</strong>
            <p>{event.actor} · {event.outcome}{event.reasonCode ? ` · ${event.reasonCode}` : ''}</p>
            <time dateTime={event.createdAt}>{reportDate(event.createdAt)}</time>
          </li>)}
        </ol>}
    </section>
  </div>
}

export function ContactReviewPage() {
  const { id } = useParams()
  const [token, setToken] = useState(() => window.location.hash.slice(1) || '')
  const previewRequest = useRef(null)
  const [preview, setPreview] = useState(null)
  const [error, setError] = useState(null)
  const [busy, setBusy] = useState(false)
  const [notice, setNotice] = useState('')
  const [checked, setChecked] = useState(false)

  useEffect(() => {
    if (window.location.hash) {
      window.history.replaceState(null, '', `${window.location.pathname}${window.location.search}`)
    }
  }, [])

  useEffect(() => {
    if (!token) return
    let active = true
    const key = `${id}:${token}`
    if (previewRequest.current?.key !== key) {
      previewRequest.current = { key, promise: previewVerification({ requestId: id, token }) }
    }
    previewRequest.current.promise.then((data) => {
      if (active) setPreview(data)
    }).catch((issue) => { if (active) setError(issue) })
    return () => { active = false }
  }, [id, token])

  async function respond(decision) {
    if (!preview || !checked || busy || !token) return
    setBusy(true); setError(null); setNotice('')
    const proof = { requestId: id, token }
    try {
      if (preview.purpose === 'enrollment') {
        await respondToEnrollment({ ...proof, decision, consentVersion: preview.consentVersion })
      } else {
        await respondToIncident({ ...proof, decision })
      }
      setToken('')
      setNotice(preview.purpose === 'enrollment'
        ? decision === 'accept' ? 'Consent recorded. The 24-hour cooling period has started.' : 'Enrollment declined. The invitation is no longer usable.'
        : decision === 'confirm' ? 'Your response was recorded. The owner must still make a separate review decision.' : 'Your denial was recorded. The simulated request remains paused.')
    } catch (issue) { setError(issue) } finally { setBusy(false) }
  }

  return <main className="isolated-status contact-review-page">
    <h1>TrustGate AI · contact review</h1>
    <p>This page uses a one-time capability and does not use the account owner’s session. Email access shows control of an inbox, not independent proof of identity.</p>
    {token === '' && !notice && <ErrorState>This invitation is missing, expired, or already used.</ErrorState>}
    {error && <ErrorState>This invitation is unavailable, expired, or already used.</ErrorState>}
    {preview && !notice && <section className="account-panel">
      {preview.purpose === 'enrollment' ? <>
        <h2>Consent to become a trusted contact</h2>
        <p>Hello {preview.contactName}. TrustGate AI will ask you to explicitly consent to review one exact simulated request.</p>
        <p>{preview.identityAssurance === 'synthetic_only'
          ? 'The synthetic demo inbox proves no real identity or private mailbox ownership.'
          : 'Accepting records access to this email channel, not real-world identity, and starts a 24-hour cooling period.'}</p>
        <p>Invitation expires {new Date(preview.expiresAt).toLocaleString()}.</p>
      </> : <>
        <h2>Review one simulated request</h2>
        <p>Hello {preview.contactName}. Independently check with the person using a channel you already know.</p>
        <p className="account-help">{preview.identityAssurance === 'synthetic_only'
          ? 'This synthetic inbox proves no real identity or private mailbox ownership.'
          : 'Email access shows control of this inbox only; it does not independently prove identity.'}</p>
        <dl className="finance-summary">
          <div><dt>Amount</dt><dd>{new Intl.NumberFormat('en-IN', { style: 'currency', currency: preview.currency }).format(preview.amountMinor / 100)}</dd></div>
          <div><dt>Recipient</dt><dd>{preview.beneficiaryName}</dd></div>
          <div><dt>Method and purpose</dt><dd>{preview.method.replaceAll('_', ' ')} · {preview.purposeLabel}</dd></div>
          <div><dt>Expires</dt><dd>{new Date(preview.expiresAt).toLocaleString()}</dd></div>
        </dl>
        <p>Confirming is an advisory check. The payment remains paused until the owner completes a fresh review.</p>
      </>}
      <label className="settings-toggle"><input type="checkbox" checked={checked} onChange={(event) => setChecked(event.target.checked)} />
        {preview.purpose === 'enrollment' ? 'I understand and explicitly choose whether to consent.' : 'I have independently checked this request and understand my response does not complete a payment.'}
      </label>
      {preview.purpose === 'enrollment' ? <div className="account-links">
        <button className="retry-button" type="button" disabled={!checked || busy} onClick={() => respond('accept')}>Accept and consent</button>
        <button className="secondary-action" type="button" disabled={!checked || busy} onClick={() => respond('decline')}>Decline invitation</button>
      </div> : <div className="account-links">
        <button className="retry-button" type="button" disabled={!checked || busy} onClick={() => respond('confirm')}>Confirm this request</button>
        <button className="secondary-action" type="button" disabled={!checked || busy} onClick={() => respond('deny')}>Deny this request</button>
      </div>}
    </section>}
    {notice && <p role="status">{notice}</p>}
    <p><Link to="/">Return to TrustGate AI</Link></p>
  </main>
}

export function DemoInboxPage() {
  const [destination, setDestination] = useState('')
  const [data, setData] = useState(null)
  const [error, setError] = useState(null)
  const [busy, setBusy] = useState(false)

  async function open(event) {
    event.preventDefault()
    setBusy(true); setError(null); setData(null)
    try { setData(await loadDemoInbox(destination)) } catch (issue) { setError(issue) } finally { setBusy(false) }
  }

  return <main className="isolated-status contact-review-page">
    <h1>Isolated demo inbox</h1>
    <p>This inbox contains synthetic invitations only. The assigned demo address does not prove anyone’s real identity or send email.</p>
    <form className="account-form" onSubmit={open}>
      <label>Assigned synthetic destination<select value={destination} onChange={(event) => setDestination(event.target.value)} required>
        <option value="">Choose the destination used for enrollment</option>
        {destinations.map((address) => <option key={address} value={address}>{address}</option>)}
      </select></label>
      <button className="retry-button" disabled={busy || !destination}>{busy ? 'Checking inbox…' : 'Open demo inbox'}</button>
    </form>
    {error && <ErrorState>Could not open this demo inbox. Check the selected synthetic destination and local API.</ErrorState>}
    {data && <section className="account-panel">
      <h2>Messages for {destination}</h2>
      <p className="account-help">Identity assurance: synthetic only. Links expire and can be used once.</p>
      {data.items.length === 0 && <p>No active demo invitations are available.</p>}
      <ul className="finding-list">{data.items.map((item) => <li key={item.verificationId}>
        <strong>{item.purpose === 'enrollment' ? 'Contact consent invitation' : 'Simulated request review'}</strong>
        <p>Expires {new Date(item.expiresAt).toLocaleString()}</p>
        <a className="text-action" href={item.link}>Open invitation</a>
      </li>)}</ul>
    </section>}
    <p><Link to="/">Return to TrustGate AI</Link></p>
  </main>
}
