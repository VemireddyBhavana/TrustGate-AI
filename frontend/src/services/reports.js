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
  const kind = ['audio', 'video', 'financial'].includes(incident.kind) ? incident.kind : 'message'
  downloadJson(report, `trustgate-${kind}-report-${safeId}.json`)
}

export function createVerificationReport(record, generatedAt = new Date()) {
  if (!record?.id || !record.createdAt || !Array.isArray(record.timeline)) {
    throw new TypeError('A saved verification detail is required.')
  }
  const context = record.financialContext
  const binding = record.binding ?? {}
  return {
    schemaVersion: 1,
    product: 'TrustGate AI',
    generatedAt: generatedAt.toISOString(),
    verification: {
      id: record.id,
      purpose: record.purpose,
      status: record.status,
      transport: record.transport,
      deliveryStatus: record.deliveryStatus,
      deliveryEventStatus: record.deliveryEventStatus ?? null,
      contactId: record.contactId,
      contactVersion: record.contactVersion,
      createdAt: record.createdAt,
      expiresAt: record.expiresAt,
      simulation: record.simulation === true,
    },
    binding: {
      incidentId: binding.incidentId ?? null,
      transactionId: binding.transactionId ?? null,
      transactionVersion: binding.transactionVersion ?? null,
      assessmentId: binding.assessmentId ?? null,
      assessmentVersion: binding.assessmentVersion ?? null,
      riskAssessmentId: binding.riskAssessmentId ?? null,
      riskPolicyVersion: binding.riskPolicyVersion ?? null,
      riskNormalizationVersion: binding.riskNormalizationVersion ?? null,
      financialBindingDigest: binding.financialBindingDigest ?? null,
      snapshotDigest: binding.snapshotDigest ?? null,
    },
    financialContextStatus: record.financialContextStatus ?? 'unavailable',
    financialContext: context ? {
      id: context.id,
      amountMinor: context.amountMinor,
      currency: context.currency,
      beneficiaryId: context.beneficiaryId,
      beneficiaryName: context.beneficiaryName,
      referenceHint: context.referenceHint,
      method: context.method,
      purpose: context.purpose,
      state: context.state,
      stateVersion: context.stateVersion,
      gate: context.gate,
      reasonCode: context.reasonCode,
      snapshotDigest: context.snapshotDigest,
      simulation: context.simulation === true,
    } : null,
    timeline: record.timeline.map(event => ({
      id: event.id,
      event: event.event,
      actor: event.actor,
      outcome: event.outcome,
      reasonCode: event.reasonCode ?? null,
      createdAt: event.createdAt,
    })),
    note: 'Events are read from retained audit records. A contact response is advisory, does not prove identity, and cannot authorize a real payment. Any linked payment is simulated.',
  }
}

export function downloadVerificationReport(record) {
  const report = createVerificationReport(record)
  const safeId = String(record.id).replace(/[^a-zA-Z0-9_-]/g, '_').slice(0, 64) || 'verification'
  downloadJson(report, `trustgate-verification-report-${safeId}.json`)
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
