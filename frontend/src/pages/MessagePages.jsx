import { useRef, useState } from 'react'
import { Link, Navigate, Outlet, useOutletContext, useParams } from 'react-router-dom'
import { protectedRequest } from '../services/auth.js'
import useRead from '../hooks/usePrivateRead.js'
import { AudioResult } from './AudioScanner.jsx'

const MAX_CHARS = 8000
const statusLabels = {
  available: 'Evaluated', unavailable: 'Unavailable', inconclusive: 'Inconclusive',
  not_evaluated: 'Not evaluated',
}
const languageNames = { en: 'English', hi: 'Hindi', te: 'Telugu', mixed: 'Mixed language', unknown: 'Uncertain' }
const linkLabels = {
  embedded_user_info: 'User information in the link', ip_address_host: 'IP address as the host',
  many_domain_labels: 'Many domain labels', internationalized_domain: 'Internationalized domain',
  security_terms_in_domain: 'Security-related words in the domain', shortened_link: 'Shortened link',
  heavy_encoding: 'Several encoded characters', unusual_structure: 'Unusual structure',
  malformed_host: 'Malformed host', malformed_link: 'Malformed link',
}

function feedback(error) {
  if (error?.status === 401) return 'Your session ended. Sign in again to continue.'
  if (error?.status === 404) return 'This incident is unavailable.'
  if (error?.status === 429) return 'The request limit was reached. Try again shortly.'
  if (error?.status === 413 || error?.status === 422) return 'Check the message length and format.'
  return 'The service could not complete the request. Try again shortly.'
}

function RequestError({ error }) {
  return <p className="account-error" role="alert">{feedback(error)} {error?.status === 401 && <Link to="/login">Sign in</Link>}</p>
}

export function MessageAccess() {
  const account = useOutletContext()
  if (account.pending) return <p role="status">Checking your session…</p>
  if (!account.profile && account.problem && account.problem !== 'expired') return (
    <section className="account-panel"><h1>Scanner unavailable</h1><RequestError error={account.problem} /><button className="retry-button" type="button" onClick={account.restore}>Try again</button></section>
  )
  if (!account.profile) return <Navigate to="/login" replace state={{ expired: account.problem === 'expired' }} />
  return (
    <section className="scanner-workspace">
      <nav className="scanner-nav" aria-label="Account tools">
        <Link to="/scan">Scan a message</Link><Link to="/incidents">Incident history</Link><Link to="/profile">Profile</Link>
        <Link to="/audio">Scan a recording</Link>
        <Link to="/financial">Financial assessment</Link><Link to="/beneficiaries">Beneficiaries</Link><Link to="/simulations">Simulated requests</Link>
      </nav>
      <Outlet />
    </section>
  )
}

function resultDate(value) {
  return new Date(value).toLocaleString()
}

function Results({ incident }) {
  const analysis = incident.latestAnalysis
  const model = analysis.modelEvidence
  return (
    <article className="account-panel scan-result" aria-label="Message analysis result">
      <header>
        <h2>Analysis result</h2>
        <p className="account-help">{resultDate(incident.createdAt)} · {incident.source}</p>
        <Link to={`/financial?incident=${encodeURIComponent(incident.id)}`}>Assess a simulated payment for this message</Link>
      </header>
      <section className="result-section">
        <h3>Trained SMS spam model</h3>
        <p>{statusLabels[model.status]}{model.label ? ` · ${model.label === 'spam' ? 'Spam classification' : 'Ham classification'}` : ''}</p>
        {typeof model.score === 'number' && <p>Uncalibrated spam score {model.score.toFixed(3)}</p>}
        <p className="account-help">{model.interpretation}</p>
        <p className="account-help">Language evidence {languageNames[analysis.language]} · {analysis.coverage === 'limited' ? 'Limited coverage' : 'English text coverage'}</p>
      </section>
      <section className="result-section">
        <h3>Rule findings</h3>
        {analysis.signals.length ? (
          <ul className="finding-list">
            {analysis.signals.map((signal) => (
              <li key={signal.code}>
                <strong>{signal.title}</strong><span className="finding-level">{signal.severity}</span>
                <p>{signal.reason}</p><p className="finding-evidence">{signal.evidence}</p>
              </li>
            ))}
          </ul>
        ) : <p>No supported indicators were detected in this message.</p>}
        {analysis.credentialDisclosure && <p className="account-error">Keep your OTP, PIN, and password private.</p>}
      </section>
      {analysis.financialIntent && (
        <section className="result-section">
          <h3>Payment wording</h3>
          {analysis.amounts.length > 0 ? <ul>{analysis.amounts.map((entry) => <li key={entry.amountMinor}>{entry.evidence}</li>)}</ul> : <p>No explicit INR amount was found.</p>}
          {analysis.amountAmbiguous && <p>Confirm the intended amount independently.</p>}
        </section>
      )}
      {analysis.links.length > 0 && (
        <section className="result-section">
          <h3>Offline link checks</h3>
          <ul>{analysis.links.map((link) => <li key={link.index}>Link {link.index} · {link.characteristics.map((item) => linkLabels[item] ?? item).join(', ') || 'No checked characteristics detected'}</li>)}</ul>
        </section>
      )}
      <section className="result-section"><h3>Recommended actions</h3><ul>{analysis.recommendations.map((tip) => <li key={tip.code}>{tip.text}</li>)}</ul></section>
      <section className="result-section"><h3>Limitations</h3><ul>{analysis.limitations.map((note) => <li key={note}>{note}</li>)}</ul></section>
    </article>
  )
}

export function ScanPage() {
  const available = useRead('/analysis/messages/availability')
  const [text, setText] = useState('')
  const [incident, setIncident] = useState(null)
  const [error, setError] = useState(null)
  const [pending, setPending] = useState(false)
  const inFlight = useRef(false)
  const count = Array.from(text).length

  async function submit(event) {
    event.preventDefault()
    if (!text.trim() || count > MAX_CHARS || inFlight.current) return
    inFlight.current = true
    setPending(true)
    setError(null)
    setIncident(null)
    const form = new FormData(event.currentTarget)
    try {
      const data = await protectedRequest('/analysis/messages', {
        method: 'POST', payload: { text, source: form.get('source'), languageHint: form.get('language') },
      })
      setIncident(data)
      setText('')
    } catch (issue) {
      setError(issue)
    } finally {
      inFlight.current = false
      setPending(false)
    }
  }

  return (
    <>
      <section className="account-panel">
        <header><h1>Scan a message</h1><p className="account-help">English spam classification with selected Hindi and Telugu rules. Remove private codes and account details before submitting.</p></header>
        <p role="status" className="account-help">
          {available.loading ? 'Checking model availability…' : available.error ? 'Model availability could not be checked.' : available.data.status === 'available' ? 'Trained SMS spam model available.' : 'Trained model unavailable. Rule and offline link checks are available.'}
        </p>
        <form className="account-form" onSubmit={submit} aria-busy={pending}>
          <div className="scan-selectors">
            <label>Source<select name="source" defaultValue="sms"><option value="sms">SMS</option><option value="whatsapp">WhatsApp</option><option value="email">Email</option></select></label>
            <label>Language hint<select name="language" defaultValue="auto"><option value="auto">Auto-detect</option><option value="en">English</option><option value="hi">Hindi</option><option value="te">Telugu</option></select></label>
          </div>
          <label>Message<textarea value={text} onChange={(event) => setText(event.target.value)} disabled={pending} required rows={7} aria-describedby="message-count" /></label>
          <p id="message-count" className={count > MAX_CHARS ? 'account-error' : 'account-help'}>{count.toLocaleString()} / 8,000 characters</p>
          <button type="submit" className="retry-button" disabled={pending || !text.trim() || count > MAX_CHARS}>{pending ? 'Analyzing…' : 'Analyze message'}</button>
          {pending && <p role="status">Analyzing the submitted text…</p>}
        </form>
        {error && <RequestError error={error} />}
      </section>
      {incident && <div aria-live="polite"><Results incident={incident} /></div>}
    </>
  )
}

function HistoryList({ pages, changePage }) {
  const cursor = pages.at(-1)
  const state = useRead(`/incidents?limit=20${cursor ? `&cursor=${encodeURIComponent(cursor)}` : ''}`)
  if (state.loading) return <p role="status">Loading incident history…</p>
  if (state.error) return <><RequestError error={state.error} /><button className="retry-button" type="button" onClick={state.retry}>Try again</button></>
  if (!state.data.items.length && pages.length === 1) return <p>No messages analyzed yet. <Link to="/scan">Scan a suspicious message</Link> or <Link to="/audio">scan a recording</Link> to begin.</p>
  return (
    <>
      <ul className="finding-list">
        {state.data.items.map((incident) => (
          <li key={incident.id}>
            <Link to={`/incidents/${incident.id}`}>{incident.preview}</Link>
            <p className="account-help">{resultDate(incident.createdAt)} · {incident.source} · {incident.status} · {incident.indicatorCount} indicators</p>
          </li>
        ))}
      </ul>
      <div className="scanner-nav">
        {pages.length > 1 && <button type="button" onClick={() => changePage(pages.slice(0, -1))}>Previous page</button>}
        {state.data.nextCursor && <button type="button" onClick={() => changePage([...pages, state.data.nextCursor])}>Next page</button>}
      </div>
    </>
  )
}

export function HistoryPage() {
  const [pages, setPages] = useState([null])
  return <section className="account-panel"><h1>Incident history</h1><HistoryList key={pages.at(-1) ?? 'first'} pages={pages} changePage={setPages} /></section>
}

function IncidentResult({ id }) {
  const result = useRead(`/incidents/${encodeURIComponent(id)}`)
  if (result.loading) return <p role="status">Loading incident…</p>
  if (result.error) return <section className="account-panel"><h1>Incident details</h1><RequestError error={result.error} /></section>
  return result.data.kind === 'audio' ? <AudioResult incident={result.data} /> : <Results incident={result.data} />
}

export function IncidentPage() {
  const { id } = useParams()
  return <IncidentResult key={id} id={id} />
}
