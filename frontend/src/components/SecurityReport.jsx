import { useEffect, useState } from 'react'
import { ArrowLeft, Download, FileText, Printer, ShieldAlert, ShieldCheck } from 'lucide-react'
import { Link } from 'react-router-dom'
import '@fontsource/noto-sans-devanagari/devanagari-400.css'
import '@fontsource/noto-sans-telugu/telugu-400.css'
import { reportDate, reportTitles, statusLabels, modalityNames } from '../services/reportPresentation.js'
import '../report.css'

function Status({ value }) {
  return <span className={`report-status report-status-${value}`}>{statusLabels[value] ?? value}</span>
}

function Facts({ entries, technical = false }) {
  return <dl className={`report-facts${technical ? ' report-facts-technical' : ''}`}>{entries.map(([label, value]) =>
    <div key={label}><dt>{label}</dt><dd>{technical ? <code>{value}</code> : value}</dd></div>
  )}</dl>
}

function EvidenceOverview({ rows, languages }) {
  return <section className="report-section">
    <h2>Evidence coverage</h2>
    {!!languages?.length && <p className="report-muted">Saved language coverage · {languages.join(' · ')}</p>}
    <table className="report-table report-coverage">
      <thead><tr><th scope="col">Source</th><th scope="col">Saved status</th><th scope="col">What was assessed</th></tr></thead>
      <tbody>{rows.map(row => <tr key={row.key}>
        <th scope="row">{row.title}</th><td><Status value={row.status} /></td><td>{row.description}</td>
      </tr>)}</tbody>
    </table>
    <p className="report-muted">A check without a finding applies to the evidence examined. Missing or unavailable evidence leaves an open question.</p>
  </section>
}

function Findings({ groups }) {
  return <section className="report-section">
    <h2>Security findings</h2>
    {groups.length ? groups.map(group => <div className="report-finding-group" key={group.key}>
      <h3>{group.title}</h3>
      <ul>{group.findings.map((finding, index) => <li key={`${finding.code}-${index}`}>
        <strong>{finding.title}</strong>
        <span className="report-source">{finding.sources.join(' / ')}</span>
        <p>{finding.description}</p>
      </li>)}</ul>
    </div>) : <p>The saved findings contain no detected security indicators. Review the reported coverage and limitations.</p>}
  </section>
}

function Decision({ report }) {
  const modelDescriptions = [...new Set(report.models.filter(model => model.modelLabel).map(model => model.description))]
  return <section className="report-section">
    <h2>Why This Decision Was Made</h2>
    {report.rules.length
      ? <ul className="report-prose-list">{report.rules.map(rule => <li key={rule.code}>{rule.text}</li>)}</ul>
      : <p>{report.summary}</p>}
    {report.kind === 'risk' && report.tone === 'restricted' &&
      <p>A non-spam SMS classification provides context about spam. A saved credential restriction takes precedence.</p>}
    {!!modelDescriptions.length && <ul className="report-prose-list">{modelDescriptions
      .map(description => <li key={description}>{description}</li>)}</ul>}
    {!!report.differences.length && <>
      <h3>Findings that differ</h3>
      <ul className="report-prose-list">{report.differences.map((difference, index) => <li key={index}>{difference}</li>)}</ul>
    </>}
    {!!report.limits.length && <>
      <h3>Gaps and limitations</h3>
      <ul className="report-prose-list">{report.limits.map((limit, index) => <li key={index}>
        <strong>{limit.title}{limit.status && ` · ${limit.status}`}</strong>{limit.description && ` — ${limit.description}`}
      </li>)}</ul>
    </>}
  </section>
}

function VerificationTimeline({ events }) {
  if (!events?.length) return <section className="report-section">
    <h2>Persisted event timeline</h2>
    <p>No retained audit events are available for this verification.</p>
  </section>
  return <section className="report-section">
    <h2>Persisted event timeline</h2>
    <p className="report-muted">Events below are loaded from the owner-scoped audit log; no status history is inferred.</p>
    <table className="report-table report-audit-table">
      <thead><tr><th scope="col">Event</th><th scope="col">Actor / outcome</th><th scope="col">Recorded time</th></tr></thead>
      <tbody>{events.map(event => <tr key={event.id}>
        <th scope="row">{event.title}</th>
        <td>{event.actor} · {event.outcome}{event.reasonCode && <span className="report-audit-secondary">{event.reasonCode}</span>}</td>
        <td>{reportDate(event.createdAt)}</td>
      </tr>)}</tbody>
    </table>
  </section>
}

function Appendix({ report }) {
  const producers = [...new Set([
    ...report.sources.map(source => source.producerVersion),
    ...report.observations.map(item => item.provenance?.producerVersion || item.version || item.ruleVersion),
  ].filter(Boolean))]
  const alias = version => version ? `P${producers.indexOf(version) + 1}` : '—'
  return <section className="report-section report-appendix">
    <h2>Technical appendix</h2>
    <p className="report-muted">Full references and raw status codes for audit and record matching.</p>
    <Facts entries={report.trace.filter(([, value]) => value != null)} technical />
    {!!report.sources.length && <>
      <h3>Evidence source references</h3>
      <table className="report-table report-audit-table">
        <thead><tr><th scope="col">Source</th><th scope="col">Incident / analysis IDs</th><th scope="col">Revision and time</th></tr></thead>
        <tbody>{report.sources.map(source => <tr key={source.alias}>
          <th scope="row">{source.alias}<span className="report-audit-secondary">{modalityNames[source.kind]}</span></th>
          <td><code>{source.incidentId}</code><br /><code>{source.analysisId}</code></td>
          <td>Result v{source.version ?? '—'} · {alias(source.producerVersion)}
            <span className="report-audit-secondary">{reportDate(source.observedAt)}</span></td>
        </tr>)}</tbody>
      </table>
    </>}
    {!!producers.length && <>
      <h3>Model and rule versions</h3>
      <dl className="report-producers">{producers.map((producer, index) => <div key={producer}>
        <dt>P{index + 1}</dt><dd><code>{producer}</code></dd>
      </div>)}</dl>
    </>}
    {!!report.rules.length && <p><strong>Applied decision rule identifiers</strong>{' '}
      {report.rules.map(rule => <code className="report-rule" key={rule.code}>{rule.code}</code>)}
    </p>}
    {!!report.observations.length && <>
      <h3>Observation status log</h3>
      <table className="report-table report-audit-table">
        <thead><tr><th scope="col">Observation</th><th scope="col">Technical status</th><th scope="col">Source / producer</th></tr></thead>
        <tbody>{report.observations.map((item, index) => <tr key={item.id ?? `${item.code}-${index}`}>
          <th scope="row"><code>{item.code}</code></th>
          <td><code>{item.status}</code>{(item.modelLabel ?? item.label) && <> · <code>{item.modelLabel ?? item.label}</code></>}</td>
          <td>{item.source} · {alias(item.provenance?.producerVersion || item.version || item.ruleVersion)}</td>
        </tr>)}</tbody>
      </table>
    </>}
  </section>
}

export default function SecurityReport({ report, backTo, download, pending = false }) {
  const [feedback, setFeedback] = useState(null)
  const title = reportTitles[report.kind]
  const fileTitle = `TrustGate-AI-${report.reference}`
  const Icon = report.tone === 'neutral' ? ShieldCheck : ShieldAlert
  const backLabel = report.kind === 'verification' ? 'Back to verification record' : 'Back to assessment'

  useEffect(() => {
    const previousTitle = document.title
    document.title = fileTitle
    return () => { document.title = previousTitle }
  }, [fileTitle])

  async function print() {
    setFeedback('preparing')
    try {
      await document.fonts?.ready
      window.print()
      setFeedback(null)
    } catch {
      setFeedback('print_error')
    }
  }

  async function exportJson() {
    setFeedback('exporting')
    try {
      await download()
      setFeedback('exported')
    } catch {
      setFeedback('export_error')
    }
  }

  const busy = pending || ['preparing', 'exporting'].includes(feedback)
  return <div className="security-report-preview">
    <nav className="security-report-toolbar" aria-label="Report actions">
      <Link className="secondary-action" to={backTo}><ArrowLeft size={16} aria-hidden="true" /> {backLabel}</Link>
      <div>
        <button className="secondary-action" type="button" disabled={busy} onClick={exportJson}><Download size={16} aria-hidden="true" /> Download JSON</button>
        <button className="retry-button" type="button" disabled={busy} onClick={print}><Printer size={16} aria-hidden="true" /> Print / Save as PDF</button>
      </div>
      {busy && <p role="status">{feedback === 'exporting' ? 'Preparing JSON…' : 'Preparing report…'}</p>}
      {feedback === 'exported' && <p role="status">JSON download started.</p>}
      {feedback === 'export_error' && <p role="alert">Could not download JSON. Try again.</p>}
      {feedback === 'print_error' && <p role="alert">Could not open the print dialog. Try again.</p>}
    </nav>
    <article className="security-report" aria-labelledby="security-report-title">
      <header className="report-cover">
        <div className="report-masthead">
          <div className="report-brand"><span><ShieldCheck size={23} aria-hidden="true" /></span> TrustGate AI</div>
          <span className="report-reference">{report.reference}</span>
        </div>
        <div className="report-title">
          <h1 id="security-report-title">{title}</h1>
          <p>Assessed {reportDate(report.date)} <span aria-label="UTC plus five hours thirty minutes">· UTC+05:30</span></p>
        </div>
        <div className={`report-decision report-decision-${report.tone}`}>
          <div className="report-decision-label"><Icon size={21} aria-hidden="true" />
            <div><span>{report.kind === 'risk' ? 'Overall concern' : report.kind === 'verification' ? 'Verification outcome' : 'Assessment outcome'}</span><strong>{report.outcome}</strong></div>
          </div>
          <p>{report.summary}</p>
          <Facts entries={[
            ['Simulated amount', report.amount ?? 'No amount linked'],
            ['Financial status', report.restriction],
            ['Independent verification', report.verification],
          ]} />
        </div>
        <section className="report-actions-summary">
          <h2>Recommended next actions</h2>
          {report.recommendations.length ? <ol>{report.recommendations.map((step, index) => <li key={index}>{step}</li>)}</ol>
            : <p>Review the saved findings and verify unexpected requests through a channel you trust.</p>}
        </section>
        <p className="report-disclosure"><FileText size={16} aria-hidden="true" /> All payments are simulated. This report provides security guidance and carries no financial authority.</p>
      </header>
      <EvidenceOverview rows={report.coverage} languages={report.detectedLanguages} />
      {!!report.payment.length && <section className="report-section">
        <h2>Financial context</h2>
        <Facts entries={report.payment} />
        <p className="report-muted">Reassess if the amount, beneficiary, destination or supporting evidence changes.</p>
      </section>}
      {report.kind === 'verification' && <VerificationTimeline events={report.timeline} />}
      <Findings groups={report.groups} />
      <Decision report={report} />
      <Appendix report={report} />
    </article>
  </div>
}
