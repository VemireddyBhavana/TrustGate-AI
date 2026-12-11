import { Link, useParams } from 'react-router-dom'
import SecurityReport from '../components/SecurityReport.jsx'
import { ErrorState, LoadingState } from '../components/ui.jsx'
import usePrivateRead from '../hooks/usePrivateRead.js'
import { downloadVerificationReport } from '../services/reports.js'
import { verificationPresentation } from '../services/reportPresentation.js'

const identifier = /^[a-f0-9]{24}$/

export default function VerificationReportPage() {
  const { id } = useParams()
  const known = identifier.test(id ?? '')
  const read = usePrivateRead(known ? `/verifications/${encodeURIComponent(id)}` : null)

  if (read.loading) return <LoadingState label="Loading your saved verification report…" />
  if (!known || read.error || !read.data || read.data.id !== id) {
    return <ErrorState retry={read.error?.status === 503 ? read.retry : undefined}>
      This saved verification report is unavailable. <Link to="/verifications">Open verification history</Link>
    </ErrorState>
  }

  return <SecurityReport
    report={verificationPresentation(read.data)}
    backTo={`/verifications/${read.data.id}`}
    download={() => downloadVerificationReport(read.data)}
  />
}
