import useSystemStatus from '../hooks/useSystemStatus.js'
import { Link } from 'react-router-dom'

const backendStates = {
  checking: ['Checking', 'Waiting for a response from the local API.'],
  online: ['Online', 'The FastAPI service responded to the health check.'],
  unavailable: ['Unavailable', 'Start the local backend, then check again.'],
  timeout: ['Timed out', 'The local API took too long to respond. Check that it is running.'],
}

const databaseStates = {
  waiting: ['Not checked', 'The backend must respond before the database can be checked.'],
  checking: ['Checking', 'The backend is testing the database connection.'],
  available: ['Ready', 'The backend reached MongoDB and verified transaction-capable topology.'],
  unavailable: ['Unavailable', 'Check that the local replica set is running and configured.'],
  unknown: ['Unknown', 'The backend did not return a usable readiness result.'],
  timeout: ['Timed out', 'The database status check took too long. Try checking again.'],
}

function ServiceStatus({ label, state, states }) {
  const [title, description] = states[state]

  return (
    <div className="status-row">
      <div>
        <h3 className="font-semibold">{label}</h3>
        <p className="status-description">{description}</p>
      </div>
      <p className={`status-pill state-${state}`}><span aria-hidden="true" />{title}</p>
    </div>
  )
}

export default function FoundationPage() {
  const { backend, database, retry } = useSystemStatus()
  const checking = backend === 'checking' || database === 'checking'

  return (
    <main className="mx-auto max-w-5xl px-5 pb-16 pt-7 sm:px-8 sm:pt-10">
      <header className="flex flex-wrap items-center justify-between gap-4 border-b border-white/15 pb-5">
        <p className="brand"><span aria-hidden="true" />TrustGate AI</p>
        <p className="prototype-label">Development prototype</p>
      </header>

      <section className="intro" aria-labelledby="page-title">
        <p className="phase-label">Phase 5 · Financial risk checks</p>
        <h1 id="page-title">Stop Fraud Before Money Is Transferred.</h1>
        <p className="intro-description">
          A financial fraud prevention project that helps people pause and independently verify suspicious payment requests. This prototype uses simulated payments.
        </p>
        <nav className="account-links" aria-label="Account">
          <Link to="/scan">Scan a message</Link>
          <Link to="/financial">Assess a simulated payment</Link>
          <Link className="retry-button" to="/login">Sign in</Link>
          <Link to="/register">Create a demo account</Link>
        </nav>
      </section>

      <section className="status-panel" aria-labelledby="services-title">
        <div className="status-heading">
          <h2 id="services-title">Local service status</h2>
          <button type="button" className="retry-button" onClick={retry} disabled={checking}>Check again</button>
        </div>
        <div role="status" aria-live="polite" aria-atomic="true">
          <ServiceStatus label="Backend API" state={backend} states={backendStates} />
          <ServiceStatus label="Database" state={database} states={databaseStates} />
        </div>
      </section>
    </main>
  )
}
