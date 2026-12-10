import { useState } from 'react'
import { Link } from 'react-router-dom'
import { downloadAnalysisReport } from '../services/reports.js'

export default function ReportDownloadButton({ incident }) {
  const [error, setError] = useState(false)

  function download() {
    setError(false)
    try {
      downloadAnalysisReport(incident)
    } catch {
      setError(true)
    }
  }

  return (
    <div className="report-download">
      <Link to={`/reports/${incident.kind}/${incident.kind === 'financial' ? incident.latestAnalysis.id : incident.id}`}>Open printable report</Link>
      <button className="secondary-action" type="button" onClick={download}>Download analysis report (JSON)</button>
      <p className="account-help">Includes the saved findings and may contain sensitive text. Keep the downloaded file private.</p>
      {error && <p className="account-error" role="alert">The browser could not create the report download. Try again or use another browser.</p>}
    </div>
  )
}
