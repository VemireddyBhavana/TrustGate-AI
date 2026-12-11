import { concernLabels, money, readable } from './risk.js'

export const reportTitles = {
  message: 'Message Analysis', audio: 'Audio Analysis', video: 'Video Analysis', financial: 'Financial Assessment',
  risk: 'Combined Fraud Risk Assessment', verification: 'Trusted Contact Verification Report',
}

const prefixes = { message: 'MSG', audio: 'AUD', video: 'VID', financial: 'FIN', risk: 'RISK', verification: 'VER' }
export const modalityNames = {
  message: 'Message analysis', audio: 'Audio analysis', financial: 'Financial assessment',
  beneficiary: 'Beneficiary assessment', video: 'Video analysis', synthetic_voice: 'Synthetic voice detection', synthetic_video: 'Synthetic video analysis',
}
const languages = { en: 'English', hi: 'Hindi (हिन्दी)', te: 'Telugu (తెలుగు)', mixed: 'Mixed languages' }
const categories = [
  ['credential', 'Credential protection'], ['identity', 'Identity and impersonation'],
  ['pressure', 'Urgency and pressure'], ['isolation', 'Secrecy and verification avoidance'],
  ['amount', 'Payment amount'], ['recipient', 'Beneficiary and destination'],
  ['link', 'Suspicious links'], ['payment', 'Payment wording'], ['activity', 'Simulated payment activity'],
  ['quality', 'Recording and media quality'], ['other', 'Other findings'],
]

const wording = {
  credential_request: ['Credential request', 'The saved wording asks for a one-time code, password, PIN or other private credential.'],
  credential_disclosure: ['Credential request', 'The saved wording asks for a one-time code, password, PIN or other private credential.'],
  impersonation: ['Claimed identity or authority', 'The wording claims a familiar identity or authority. Verify the claim through a known channel.'],
  urgency: ['Urgent wording', 'The wording pressures the recipient to act quickly.'],
  emergency: ['Claimed emergency', 'The wording describes an emergency that should be checked independently.'],
  threat: ['Threat or penalty', 'The wording threatens a negative consequence.'],
  emotional_pressure: ['Emotional pressure', 'The wording attempts to influence the recipient through emotion.'],
  secrecy: ['Request for secrecy', 'The wording asks the recipient to keep the request secret.'],
  verification_avoidance: ['Discourages verification', 'The wording discourages checking the request independently.'],
  suspicious_url: ['Suspicious link characteristics', 'An offline check found link characteristics that warrant review.'],
  financial_intent: ['Payment wording', 'The saved wording asks about money or payment.'],
  claimed_beneficiary: ['Different payment destination mentioned', 'The wording describes a different payment destination.'],
  amount_mismatch: ['Payment amount mismatch', 'The saved wording amount differs from the assessed amount.'],
  amount_baseline: ['Typical payment amount', 'There is not enough eligible transaction history to establish a normal payment amount.'],
  unusual_amount: ['Unusual simulated amount', 'The amount triggered the saved rule for comparison with eligible simulator history.'],
  ambiguous_amount: ['Unclear payment amount', 'The linked evidence contains multiple or unclear amounts.'],
  unfamiliar_recipient: ['Recipient familiarity', 'Recipient familiarity could not be established from available history.'],
  new_recipient: ['Newly entered recipient', 'This recipient was entered for the assessment.'],
  recent_recipient: ['Recently added recipient', 'This recipient was added recently.'],
  changed_destination: ['Changed payment destination', 'The recipient destination version changed. Prior destinations do not establish familiarity.'],
  duplicate_request: ['Repeated simulated request', 'A prior request used the same amount and destination.'],
  near_duplicate_request: ['Similar simulated request', 'A prior request used a similar amount and the same destination.'],
  request_velocity: ['Recent request activity', 'The recent request count reached the simulator rule threshold.'],
  beneficiary_binding: ['Beneficiary and destination version', 'The recorded beneficiary and destination versions were compared.'],
  message_context: ['Linked wording', 'The financial assessment checked the linked wording.'],
  message_coverage: ['Limited language coverage', 'Only supported wording checks could be applied.'],
  message_amount: ['Wording amount unavailable', 'The linked evidence supplied no single amount to compare.'],
  message_recipient: ['Recipient identity check', 'The linked wording could not establish a recipient identity.'],
  transcript_source: ['Transcript limitations', 'Speech recognition can mishear names, wording and amounts.'],
  transcription: ['Speech transcription', 'Speech transcription completed. Names, wording and amounts can still be misheard.'],
  synthetic_voice: ['Synthetic voice detection', 'No validated synthetic-voice detection model is currently available.'],
  synthetic_video: ['Synthetic video analysis', 'No validated synthetic-video model result is available.'],
  video_faces: ['Face detections', 'Face detections describe sampled frames and do not establish identity.'],
  video_quality: ['Video quality', 'A sampled quality limitation can affect review; it is not evidence of manipulation.'],
  video_evidence: ['Video analysis', 'Video analysis is not currently available.'],
  mostly_quiet: ['Quiet recording', 'Much of the recording is quiet.'],
  silent_or_very_quiet: ['Very quiet recording', 'The recording is silent or very quiet.'],
  clipping: ['Audio distortion', 'Parts of the recording may be distorted.'],
}

const categoryForCode = {
  credential_request: 'credential', credential_disclosure: 'credential', impersonation: 'identity',
  urgency: 'pressure', emergency: 'pressure', threat: 'pressure', emotional_pressure: 'pressure',
  secrecy: 'isolation', verification_avoidance: 'isolation', suspicious_url: 'link',
  financial_intent: 'payment', claimed_beneficiary: 'recipient',
  new_recipient: 'recipient', recent_recipient: 'recipient', unfamiliar_recipient: 'recipient',
  changed_destination: 'recipient', beneficiary_binding: 'recipient', unusual_amount: 'amount',
  amount_mismatch: 'amount', ambiguous_amount: 'amount', duplicate_request: 'activity',
  near_duplicate_request: 'activity', request_velocity: 'activity',
}

const ruleText = {
  credential_guard: 'Credential disclosure takes precedence over the other checks.',
  combined_warning_groups: 'Several distinct warning categories support independent verification.',
  observed_warning_group: 'The saved evidence includes a warning category that warrants review.',
  limited_observed_warnings: 'The checks that ran recorded few warning indicators. Verify unexpected requests independently.',
  insufficient_supported_checks: 'The available checks could not establish enough evidence for a concern category.',
  binding_reassessment_required: 'The saved payment context needs a fresh assessment before review.',
  simulation_review_required: 'The simulator requires review before any further action.',
  manual_review_only: 'This assessment only permits manual review under the simulation policy.',
  prior_binding_restriction: 'An earlier restriction still applies to the same payment context.',
}

const dispositions = {
  restricted: 'Simulated request restricted',
  paused: 'Paused for review',
  ready_for_review: 'Eligible for manual review',
}

export const statusLabels = {
  detected: 'Detected', not_detected: 'Checked with no finding', clear: 'Checked with no finding',
  analyzed: 'Analyzed', available: 'Analyzed', model_label: 'Analyzed',
  insufficient_history: 'Insufficient history', not_evaluated: 'Not evaluated',
  missing: 'Missing evidence', unavailable: 'Unavailable', inconclusive: 'Inconclusive', stale: 'Reassessment needed',
  pending: 'Awaiting response', confirmed: 'Response recorded', denied: 'Declined',
  expired: 'Expired', revoked: 'Revoked',
}

const formatter = new Intl.DateTimeFormat('en-IN', {
  dateStyle: 'medium', timeStyle: 'short', timeZone: 'Asia/Kolkata',
})

function uniqueLimits(limits, overview) {
  const displayed = new Set(overview.map(row => row.description))
  return limits.filter(item => {
    if (displayed.has(item.description)) return false
    displayed.add(item.description)
    return true
  })
}

export function reportDate(value) {
  const date = new Date(value)
  return value && Number.isFinite(date.getTime()) ? `${formatter.format(date)} IST` : 'Unavailable'
}

export function reportReference(kind, id) {
  return `TG-${prefixes[kind]}-${id.slice(-10).toUpperCase()}`
}

const verificationEvents = {
  contact_enrollment_requested: 'Contact enrollment requested',
  contact_consent_recorded: 'Contact explicitly consented',
  contact_consent_declined: 'Contact declined enrollment',
  verification_started: 'Verification request created',
  verification_confirmed: 'Contact response recorded',
  verification_denied: 'Contact declined the request',
  verification_expired: 'Verification request expired',
  verification_revoked: 'Verification request revoked',
  verification_delivery_failed: 'Notification delivery failed',
  verification_delivery_lost: 'Notification outcome could not be recovered',
  simulation_created: 'Simulated request created',
  simulation_cancelled: 'Simulated request cancelled',
  simulation_completed: 'Owner completed simulated review',
  simulation_review_completed: 'Owner review recorded',
}

export function verificationEventTitle(event) {
  return verificationEvents[event] ?? readable(event || 'unknown_event')
}

export function verificationPresentation(record) {
  if (!record?.id || !record.createdAt || !Array.isArray(record.timeline)) {
    throw new TypeError('A saved verification detail is required.')
  }
  const status = record.status
  const tone = status === 'confirmed' ? 'warning'
    : status === 'pending' ? 'warning'
      : status === 'denied' || status === 'expired' || status === 'revoked' ? 'restricted' : 'neutral'
  const context = record.financialContext
  const binding = record.binding ?? {}
  const payment = context ? [
    ['Simulated request ID', context.id],
    ['Beneficiary', context.beneficiaryName],
    ['Masked destination reference', context.referenceHint],
    ['Method', readable(context.method ?? 'unknown')],
    ['Purpose', readable(context.purpose ?? 'unknown')],
    ['Simulator state', readable(context.state ?? 'unknown')],
  ].filter(([, value]) => value != null) : []
  const timeline = record.timeline.map(event => ({
    id: event.id,
    event: event.event,
    title: verificationEventTitle(event.event),
    actor: readable(event.actor ?? 'unknown'),
    outcome: readable(event.outcome ?? 'unknown'),
    reasonCode: event.reasonCode ?? null,
    createdAt: event.createdAt,
  }))
  const recommendations = record.purpose === 'enrollment'
    ? status === 'confirmed'
      ? ['Wait until the full 24-hour cooling period has passed before requesting a review.', 'Consent records channel participation; it does not independently prove identity.']
      : status === 'pending'
        ? ['Wait for explicit contact consent before relying on this enrollment.', 'Do not interpret notification acceptance as proof of delivery or identity.']
        : ['This enrollment is not eligible for incident review.', 'Use only a contact who has explicitly agreed to participate.']
    : status === 'confirmed'
      ? ['Recheck the saved amount, beneficiary and destination before any owner review.', 'The contact response is advisory; only the owner may complete or cancel this simulated request.']
      : status === 'pending'
        ? ['Wait for the contact response or cancel the simulated request.', 'Do not interpret notification acceptance as proof of delivery or identity.']
        : ['Keep the simulated request restricted.', 'Create a new verification only after reviewing the saved financial context and eligibility.']

  return {
    kind: 'verification',
    id: record.id,
    reference: reportReference('verification', record.id),
    date: record.createdAt,
    outcome: statusLabels[status] ?? readable(status ?? 'unknown'),
    tone,
    summary: record.purpose === 'enrollment'
      ? 'This record documents trusted-contact consent and enrollment status.'
      : 'This record documents an advisory review of one exact simulated request.',
    restriction: context ? `Simulator state: ${readable(context.state)}` : 'No real payment is connected',
    verification: record.purpose === 'enrollment'
      ? 'Contact channel confirmation is not proof of identity.'
      : 'Advisory response only; it does not authorize or complete a payment.',
    amount: context ? money(context.amountMinor) : null,
    coverage: [{
      key: 'verification',
      title: record.purpose === 'enrollment' ? 'Contact consent' : 'Independent contact response',
      status,
      description: record.transport === 'demo'
        ? 'Synthetic demo transport; no real person or independent identity is verified.'
        : 'Email channel possession only; identity and mailbox arrival are not independently verified.',
    }],
    groups: [],
    models: [],
    recommendations,
    payment,
    limits: context || record.purpose === 'enrollment' ? [] : [{
      title: record.financialContextStatus === 'changed'
        ? 'Financial context binding changed'
        : 'Financial context unavailable',
      status: 'unavailable',
      description: record.financialContextStatus === 'changed'
        ? 'The current simulator snapshot does not match the snapshot bound to this verification. Changed financial details are omitted.'
        : 'The saved simulator record is no longer available for this report.',
    }],
    detectedLanguages: [],
    differences: [],
    rules: [],
    observations: timeline.map(event => ({
      code: event.event,
      status: event.outcome,
      source: event.actor,
      label: event.reasonCode,
    })),
    sources: [],
    timeline,
    trace: [
      ['Verification ID', record.id],
      ['Purpose', record.purpose],
      ['Contact ID', record.contactId],
      ['Contact version', record.contactVersion],
      ['Transaction ID', binding.transactionId],
      ['Transaction version', binding.transactionVersion],
      ['Financial assessment ID', binding.assessmentId],
      ['Financial assessment version', binding.assessmentVersion],
      ['Risk assessment ID', binding.riskAssessmentId],
      ['Risk policy version', binding.riskPolicyVersion],
      ['Risk normalization version', binding.riskNormalizationVersion],
      ['Financial binding digest', binding.financialBindingDigest],
      ['Simulation snapshot digest', binding.snapshotDigest],
      ['Capability expiry', record.expiresAt],
    ],
  }
}

function detail(item) {
  const [title, description] = wording[item.code] ?? []
  if (item.code === 'sms_classifier') {
    const label = item.modelLabel ?? item.label
    if (label === 'ham' || label === 'spam') return {
      title: 'English SMS classification',
      description: `Classified as ${label === 'ham' ? 'non-spam' : 'spam'} by the English SMS model. Other security warnings may still apply.`,
    }
    return { title: 'English SMS classification', description: 'No SMS model label was available for this evidence.' }
  }
  // Avoid positive wording for checks that did not detect an indicator.
  const negative = ['not_detected', 'clear'].includes(item.status)
  const diagnostic = ['detected', 'insufficient_history', 'unavailable', 'available'].includes(item.status)
  return {
    title: title || item.title || readable(item.code),
    description: negative ? (item.code === 'beneficiary_binding'
      ? 'The saved beneficiary and destination versions matched at assessment time.'
      : 'The saved check completed without that finding.')
      : (diagnostic && description) || item.description || item.reason || '',
  }
}

function normalize(item, modality, source) {
  const category = categoryForCode[item.code] || item.category || 'other'
  return {
    id: item.id, code: item.code, status: item.status, modelLabel: item.modelLabel ?? item.label,
    provenance: item.provenance, version: item.version, ruleVersion: item.ruleVersion,
    ...detail(item), category, modality, source,
    statusLabel: statusLabels[item.status] || readable(item.status),
  }
}

function findingGroups(observations) {
  const groups = new Map(categories.map(([key, title]) => [key, { key, title, findings: [] }]))
  for (const item of observations) {
    if (item.status !== 'detected' || ['coverage', 'model'].includes(item.category)) continue
    const group = groups.get(item.category) ?? groups.get('other')
    const prior = group.findings.find(row => row.title === item.title && row.description === item.description)
    if (prior) {
      if (!prior.sources.includes(item.source)) prior.sources.push(item.source)
    } else {
      group.findings.push({ ...item, sources: [item.source] })
    }
  }
  return [...groups.values()].filter(group => group.findings.length)
}

function coverageRow(key, status, description) {
  return { key, title: modalityNames[key], status, description }
}

function riskCoverage(record, observations) {
  return Object.keys(modalityNames).map(key => {
    const items = observations.filter(item => item.modality === key)
    if (key === 'video' || key === 'synthetic_voice') {
      const item = observations.find(item => item.code === (key === 'video' ? 'video_evidence' : key))
      return coverageRow(key, item?.status ?? 'not_evaluated', item?.description ||
        (key === 'video' ? 'No saved video analysis is linked.' : 'No recording was evaluated for synthetic voice.'))
    }
    if (key === 'beneficiary') {
      const item = observations.find(item => item.code === 'beneficiary_binding')
      if (!record.financialContext) return coverageRow(key, 'not_evaluated', 'No beneficiary is linked.')
      if (item?.status === 'stale') return coverageRow(key, 'stale', 'The saved beneficiary or destination version needs reassessment.')
      if (observations.some(item => item.code === 'unfamiliar_recipient' && item.status === 'insufficient_history')) {
        return coverageRow(key, 'insufficient_history', wording.unfamiliar_recipient[1])
      }
      return coverageRow(key, item ? 'analyzed' : 'not_evaluated', 'See the saved destination and familiarity checks.')
    }
    if (!record.sources.some(source => source.kind === key)) {
      return coverageRow(key, 'not_evaluated', `No saved ${key} evidence is linked.`)
    }
    if (key === 'audio') {
      const item = items.find(item => item.code === 'transcription')
      return coverageRow(key, item?.status === 'detected' ? 'analyzed' : item?.status || 'inconclusive',
        item?.status === 'detected' ? wording.transcription[1] : 'No usable transcript was recorded in the saved analysis.')
    }
    if (key === 'financial' && items.some(item => item.code === 'amount_baseline' && item.status === 'insufficient_history')) {
      return coverageRow(key, 'insufficient_history', wording.amount_baseline[1])
    }
    const finding = items.some(item => item.status === 'detected' && !['model', 'coverage'].includes(item.category))
    const checked = items.some(item => ['not_detected', 'clear'].includes(item.status))
    return coverageRow(key, finding ? 'detected' : checked ? 'not_detected' : 'analyzed',
      finding ? 'The saved assessment contains indicators. See the findings below.'
        : checked ? 'The checks that ran recorded no indicator in this source.' : 'Saved findings were reviewed. Check the limitations below.')
  })
}

export function verifiedPaymentContext(bound, saved) {
  const result = saved?.latestAnalysis
  const payment = result?.payment
  if (!bound || saved?.kind !== 'financial' || result?.id !== bound.assessmentId ||
      result?.resultVersion !== bound.assessmentVersion || !payment ||
      !['beneficiaryId', 'beneficiaryVersion', 'destinationVersion', 'amountMinor', 'currency', 'method', 'purpose']
        .every(field => bound[field] === payment[field])) return null
  return { beneficiaryName: payment.beneficiaryName, referenceHint: payment.referenceHint }
}

function paymentFacts(payment, version, review) {
  if (!payment) return []
  return [
    ['Simulated amount', money(payment.amountMinor)],
    ['Beneficiary', payment.beneficiaryName || 'Saved beneficiary'],
    ['Destination', payment.referenceHint || 'Masked destination unavailable'],
    ['Assessment version', version],
    ['Beneficiary destination version', payment.destinationVersion],
    ['Review state', review],
    ...(payment.validUntil ? [['Original review window', reportDate(payment.validUntil)]] : []),
  ].filter(([, value]) => value != null)
}

export function combinedPresentation(record, financial) {
  const sourceAliases = new Map(record.sources.map((source, index) => [source.analysisId, `S${index + 1}`]))
  const observations = record.observations.map(item => {
    const alias = sourceAliases.get(item.provenance?.analysisId)
    const source = `${modalityNames[item.modality] ?? readable(item.modality)}${alias ? ` · ${alias}` : ''}`
    return normalize(item, item.modality, source)
  })
  const { decision, financialContext } = record
  const payment = financialContext ? { ...financialContext, ...verifiedPaymentContext(financialContext, financial) } : null
  const restriction = dispositions[decision.disposition] || 'No simulated request linked'
  const rules = decision.appliedRules.map(code => ({ code, text: ruleText[code] || readable(code) }))
  const mainRule = rules.find(rule => rule.code === 'credential_guard') ||
    rules.find(rule => rule.code === 'prior_binding_restriction') || rules[0]
  const coverage = riskCoverage(record, observations)
  return {
    kind: 'risk', id: record.id, reference: reportReference('risk', record.id), date: record.createdAt,
    outcome: concernLabels[record.concern], restriction,
    tone: decision.disposition === 'restricted' || record.concern === 'restricted' ? 'restricted'
      : ['elevated_concern', 'high_concern'].includes(record.concern) || decision.disposition === 'paused' ? 'warning' : 'neutral',
    summary: financialContext && mainRule?.code === 'credential_guard'
      ? 'A saved credential request blocks creation of this simulated payment. Keep OTPs, passwords and PINs private.'
      : mainRule?.text,
    verification: readable(decision.independentVerification),
    amount: payment ? money(payment.amountMinor) : null,
    payment: paymentFacts(payment, payment?.assessmentVersion, restriction),
    coverage, groups: findingGroups(observations),
    rules, recommendations: decision.recommendations,
    models: observations.filter(item => item.code === 'sms_classifier'),
    differences: decision.contradictions.map(code => code === 'classifier_rule_divergence'
      ? 'The English SMS model returned non-spam alongside rule warnings.'
      : `Different sources recorded different outcomes for ${(wording[code]?.[0] || readable(code)).toLowerCase()}.`),
    limits: uniqueLimits(observations.filter(item => decision.missingEvidence.includes(item.code) && ![
      'not_detected', 'detected', 'model_label',
    ].includes(item.status)).map(item => ({
      title: item.title, status: item.statusLabel, description: item.description,
    })), coverage),
    trace: [
      ['Combined assessment ID', record.id], ['Subject ID', record.subjectId],
      ['Policy version', record.policyVersion], ['Evidence normalization', record.normalizationVersion],
      ['Assessment timestamp', record.createdAt], ['Evidence or review expiry', record.expiresAt],
      ...(payment ? [['Financial assessment ID', payment.assessmentId], ['Beneficiary ID', payment.beneficiaryId]] : []),
    ],
    sources: record.sources.map(source => ({ ...source, alias: sourceAliases.get(source.analysisId) })),
    observations,
  }
}

export function incidentPresentation(incident) {
  const { kind, latestAnalysis: result } = incident
  const refId = kind === 'financial' ? result.id : incident.id
  const videoAudio = kind === 'video' ? result.audio?.analysis : null
  const text = kind === 'audio' ? result.textAnalysis : kind === 'video' ? videoAudio?.textAnalysis : result
  const findings = kind === 'financial' ? result.findings : text?.signals
  const model = kind === 'financial' ? result.messageModel : text?.modelEvidence
  const source = `${modalityNames[kind]} ? S1`
  const items = (findings ?? []).map(item => normalize({ ...item, status: item.status || 'detected' }, kind, source))
  const existingCodes = new Set(items.map(item => item.code))
  for (const check of kind === 'financial' ? [] : text?.checks ?? []) {
    if (check.code !== 'sms_classifier' && !existingCodes.has(check.code) &&
        !(check.code === 'credential_disclosure' && existingCodes.has('credential_request'))) {
      items.push(normalize(check, kind, source))
    }
  }
  if (model) items.push(normalize({ code: 'sms_classifier', category: 'model', ...model }, kind, source))
  if (kind === 'audio') {
    items.push(normalize({
      code: 'transcription', status: result.transcription.status,
      category: 'coverage', description: result.transcription.reason, version: result.transcription.modelRevision,
    }, kind, source))
    items.push(normalize({ code: 'synthetic_voice', category: 'model', ...result.syntheticVoice }, kind, source))
    for (const code of result.qualityFindings ?? []) items.push(normalize({ code, category: 'quality', status: 'detected' }, kind, source))
  }
  if (kind === 'video') {
    const frameCount = result.frameSampling?.extractedCount ?? 0
    const faceCount = result.faceDetection?.detectedFaceCount ?? 0
    const visual = result.visualAnalysis ?? {}
    const transcription = videoAudio?.transcription
    items.push(normalize({
      code: 'video_faces', category: 'coverage', status: frameCount ? (faceCount ? 'detected' : 'not_detected') : 'unavailable',
      description: 'Face detections in sampled frames do not verify a person or prove that the video is genuine.',
    }, 'video', source))
    items.push(normalize({
      code: 'synthetic_video', category: 'model', status: visual.finding || 'not_evaluated',
      description: visual.message || 'No validated visual deepfake model is available.', version: visual.model?.revision,
    }, 'video', source))
    if (result.videoQuality?.findings?.length) items.push(normalize({
      code: 'video_quality', category: 'coverage', status: 'detected',
      description: result.videoQuality.findings.join(' '),
    }, 'video', source))
    items.push(normalize({
      code: 'transcription', category: 'coverage', status: transcription?.status || 'not_evaluated',
      description: transcription?.reason || 'Video audio transcription was not available.',
      version: transcription?.modelRevision,
    }, 'video', source))
    items.push(normalize({ code: 'synthetic_voice', category: 'model', status: 'not_evaluated' }, 'video', source))
  }
  const groups = findingGroups(items)
  const credential = result.credentialRestricted || text?.credentialDisclosure
  const review = dispositions[result.provisionalStatus] || 'No simulated request linked'
  const recording = kind === 'audio'
  const video = kind === 'video'
  const caption = credential ? 'The saved assessment detected wording that asks for private credentials.'
    : kind === 'financial' ? 'The financial assessment used the saved simulated amount, beneficiary and eligible history.'
      : groups.length ? 'The saved checks recorded the indicators listed in this report.'
        : 'No warning indicator is listed in the saved findings. Review the reported coverage and limitations below.'
  const coverage = video ? [
    coverageRow('video', result.frameSampling?.extractedCount ? 'available' : 'unavailable',
      'The saved result summarizes sampled frames, metadata and quality checks. It does not retain the uploaded recording.'),
    coverageRow('synthetic_video', result.visualAnalysis?.finding || 'not_evaluated',
      result.visualAnalysis?.message || 'No validated visual model was evaluated.'),
    coverageRow('audio', videoAudio?.transcription?.status || 'not_evaluated',
      videoAudio?.transcription?.status === 'available' ? wording.transcription[1] : 'No usable video transcript was saved.'),
    coverageRow('synthetic_voice', 'not_evaluated', wording.synthetic_voice[1]),
  ] : [coverageRow(kind, recording ? result.transcription.status : groups.length ? 'detected' : 'analyzed',
    recording ? (result.transcription.status === 'available' ? wording.transcription[1] : 'No usable transcript was saved.')
      : 'This report summarizes the stored checks and findings.')]
  if (recording) coverage.push(coverageRow('synthetic_voice', result.syntheticVoice.status, wording.synthetic_voice[1]))
  if (kind === 'financial') {
    const familiarity = items.find(item => item.code === 'unfamiliar_recipient')
    coverage.push(coverageRow('beneficiary', familiarity?.status ?? 'not_evaluated',
      familiarity?.status === 'insufficient_history' ? wording.unfamiliar_recipient[1] : 'See the saved beneficiary checks.'))
  }
  const detectedLanguages = [...new Set([text?.language, ...(text?.detectedLanguages ?? [])])]
    .filter(code => languages[code]).map(code => languages[code])
  return {
    kind, id: refId, reference: reportReference(kind, refId), date: incident.createdAt,
    outcome: kind === 'financial' ? review : credential ? 'Credential request detected'
      : groups.length ? 'Findings to review' : 'Saved analysis',
    restriction: review, summary: caption, tone: credential ? 'restricted' : groups.length || result.provisionalStatus === 'paused' ? 'warning' : 'neutral',
    verification: 'Recommended', amount: result.payment ? money(result.payment.amountMinor) : null,
    coverage, groups,
    models: items.filter(item => item.code === 'sms_classifier'),
    recommendations: (result.recommendedSafetyActions ?? result.recommendations ?? text?.recommendations ?? [])
      .map(item => typeof item === 'string' ? item : item.text),
    payment: paymentFacts(result.payment && { ...result.payment, validUntil: result.validUntil }, result.resultVersion, review),
    limits: uniqueLimits([
      ...items.filter(item => ['insufficient_history', 'not_evaluated', 'inconclusive', 'unavailable', 'stale'].includes(item.status))
        .map(item => ({ title: item.title, description: item.description, status: item.statusLabel })),
      ...(result.limitations ?? []).map(description => ({ title: 'Analysis limitation', description })),
    ], coverage),
    detectedLanguages, differences: [], rules: [],
    observations: items,
    trace: [
      ['Incident ID', incident.id], ['Assessment timestamp', incident.createdAt],
      ...(incident.source ? [['Input channel', incident.source]] : []),
      ...(recording ? [['Audio duration', `${result.metadata.durationSeconds.toFixed(2)} seconds`],
        ['Sampling rate', `${result.metadata.sampleRate.toLocaleString('en-IN')} Hz`]] : []),
      ...(video ? [['Video duration', `${result.metadata?.durationSeconds?.toFixed(2) ?? 'Unavailable'} seconds`],
        ['Video resolution', result.metadata?.resolution || 'Unavailable'],
        ['Sampled frames', result.frameSampling?.extractedCount ?? 0],
        ['Face detections', result.faceDetection?.detectedFaceCount ?? 0],
        ['Visual model status', result.visualAnalysis?.status || 'unavailable'],
        ['Audio track status', result.audio?.extractionStatus || 'unavailable']] : []),
    ],
    sources: [{
      alias: 'S1', kind, incidentId: incident.id, analysisId: result.id,
      version: result.resultVersion, producerVersion: result.rulesetVersion ?? result.ruleVersion ?? text?.rulesetVersion,
      observedAt: incident.createdAt,
    }],
  }
}
