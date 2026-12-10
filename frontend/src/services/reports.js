export function createAnalysisReport(incident, generatedAt = new Date()) {
  if (!incident?.id || !incident?.latestAnalysis) throw new TypeError('An analyzed incident is required.')
  let analysis = incident.latestAnalysis
  if (incident.kind === 'financial') {
    const { amountMinor, currency, method, purpose } = analysis.payment
    analysis = { ...analysis, payment: { amountMinor, currency, method, purpose } }
  }
  return {
    schemaVersion: 1,
    product: 'TrustGate AI',
    generatedAt: generatedAt.toISOString(),
    incident: {
      id: incident.id,
      kind: incident.kind,
      source: incident.source ?? null,
      createdAt: incident.createdAt,
    },
    analysis,
    note: 'This report contains saved analysis findings, not identity verification or a decision to transfer money.',
  }
}

export function downloadAnalysisReport(incident) {
  const report = createAnalysisReport(incident)
  const safeId = String(incident.id).replace(/[^a-zA-Z0-9_-]/g, '_').slice(0, 64) || 'incident'
  const kind = ['audio', 'financial'].includes(incident.kind) ? incident.kind : 'message'
  downloadJson(report, `trustgate-${kind}-report-${safeId}.json`)
}

export function downloadJson(report, filename) {
  const file = new Blob([JSON.stringify(report, null, 2)], { type: 'application/json' })
  const url = URL.createObjectURL(file)
  const link = document.createElement('a')
  link.href = url
  link.download = filename
  link.hidden = true
  document.body.append(link)
  try {
    link.click()
  } finally {
    link.remove()
    window.setTimeout(() => URL.revokeObjectURL(url), 0)
  }
}
