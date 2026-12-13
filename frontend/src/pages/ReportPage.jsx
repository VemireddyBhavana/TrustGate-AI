import { Link, useParams } from 'react-router-dom'
import { ErrorState, LoadingState } from '../components/ui.jsx'
import SecurityReport from '../components/SecurityReport.jsx'
import usePrivateRead from '../hooks/usePrivateRead.js'
import { combinedPresentation, incidentPresentation, reportTitles } from '../services/reportPresentation.js'
import { downloadAnalysisReport, downloadJson } from '../services/reports.js'

const identifier = /^[a-f0-9]{24}$/

export default function ReportPage({ combined = false }) {
  const { kind, id } = useParams()
  const known = identifier.test(id || '') && (combined || (kind !== 'risk' && Object.hasOwn(reportTitles, kind)))
  const path = combined ? `/risk/assessments/${id}/report`
    : kind === 'financial' ? `/financial/assessments/${id}` : `/incidents/${id}`
  const read = usePrivateRead(known ? path : null)
  const boundId = combined ? read.data?.assessment?.financialContext?.assessmentId : null
  const financial = usePrivateRead(identifier.test(boundId || '') ? `/financial/assessments/${boundId}` : null)
  const record = combined ? read.data?.assessment : read.data

  if (read.loading) return <LoadingState label="Loading your saved report…" />
  if (!known || read.error || !record || (combined ? record.id !== id : record.kind !== kind || !record.latestAnalysis)) {
    return <ErrorState retry={read.error?.status === 503 ? read.retry : undefined}>
      This saved report is unavailable. <Link to={combined ? '/risk' : '/reports'}>Open {combined ? 'central risk assessment' : 'security reports'}</Link>
    </ErrorState>
  }
  if (combined) return <SecurityReport report={combinedPresentation(record, financial.data)}
    pending={financial.loading} backTo={`/risk/${id}`}
    download={() => downloadJson(read.data, `trustgate-risk-report-${id}.json`)} />
  return <SecurityReport report={incidentPresentation(record)}
    backTo={kind === 'financial' ? `/financial/assessments/${id}` : `/incidents/${id}`}
    download={() => downloadAnalysisReport(record)} />
}
