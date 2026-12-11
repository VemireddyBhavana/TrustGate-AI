import { cleanup, fireEvent, render, screen, within } from '@testing-library/react'
import { MemoryRouter, Route, Routes } from 'react-router-dom'
import { afterEach, expect, test, vi } from 'vitest'
import ReportPage from './pages/ReportPage.jsx'
import VerificationReportPage from './pages/VerificationReportPage.jsx'
import { combinedPresentation, incidentPresentation, reportTitles } from './services/reportPresentation.js'
import { protectedRequest } from './services/auth.js'
import { downloadJson, downloadVerificationReport } from './services/reports.js'

vi.mock('./services/auth.js', () => ({ protectedRequest: vi.fn() }))
vi.mock('./services/reports.js', () => ({
  downloadAnalysisReport: vi.fn(),
  downloadJson: vi.fn(),
  downloadVerificationReport: vi.fn(),
}))

const id = 'a'.repeat(24)
const sourceId = 'b'.repeat(24)
const assessmentId = 'c'.repeat(24)
const beneficiaryId = 'd'.repeat(24)
const createdAt = '2026-12-10T07:00:00Z'
const provenance = { incidentId: sourceId, analysisId: assessmentId, producerVersion: 'phase4-demo', version: 1, observedAt: createdAt }
const payment = {
  assessmentId, beneficiaryId, beneficiaryVersion: 2, destinationVersion: 2, amountMinor: 50051,
  currency: 'INR', method: 'simulated_transfer', purpose: 'invoice', assessmentVersion: 1,
}
const record = {
  id, subjectId: sourceId, concern: 'restricted', createdAt, policyVersion: 'phase8-categorical-1',
  observations: [{
    id: 'first', modality: 'message', category: 'credential', code: 'credential_disclosure',
    status: 'detected', provenance,
  }, {
    id: 'second', modality: 'audio', category: 'credential', code: 'credential_disclosure',
    status: 'detected', provenance,
  }, {
    id: 'third', modality: 'message', category: 'model', code: 'sms_classifier', modelLabel: 'ham',
    status: 'model_label', provenance,
  }, {
    id: 'fourth', modality: 'video', category: 'coverage', code: 'video_evidence',
    status: 'unavailable',
  }],
  sources: [{ kind: 'message', ...provenance }],
  decision: {
    independentVerification: 'required', disposition: 'restricted', appliedRules: ['credential_guard'],
    missingEvidence: ['video_evidence'], contradictions: ['classifier_rule_divergence'],
    recommendations: ['Keep your OTP private.'],
  },
  financialContext: payment,
}
const savedFinancial = {
  kind: 'financial', latestAnalysis: {
    id: assessmentId, resultVersion: 1,
    payment: { ...payment, beneficiaryName: 'Demo Shop', referenceHint: 'sim-…hop', recipientReference: 'private-destination' },
  },
}

function visit(path) {
  render(<MemoryRouter initialEntries={[path]}><Routes>
    <Route path="/reports/:kind/:id" element={<ReportPage />} />
    <Route path="/risk/:id/report" element={<ReportPage combined />} />
    <Route path="/verifications/:id/report" element={<VerificationReportPage />} />
  </Routes></MemoryRouter>)
}

afterEach(() => {
  cleanup()
  vi.resetAllMocks()
  vi.restoreAllMocks()
})

test('combines repeated wording in the readable view and preserves each saved observation for audit', () => {
  const report = combinedPresentation(record, savedFinancial)
  expect(report.groups[0].findings).toHaveLength(1)
  expect(report.groups[0].findings[0].sources).toEqual(['Message analysis · S1', 'Audio analysis · S1'])
  expect(report.observations).toHaveLength(record.observations.length)
  expect(report.coverage.find(item => item.key === 'video').status).toBe('unavailable')
  expect(report.coverage.find(item => item.key === 'synthetic_voice').status).toBe('not_evaluated')
  expect(report.models[0].description).toContain('Classified as non-spam')
  expect(report.summary).toMatch(/blocks creation/)
  expect(report.amount).toBe('₹500.51')
  expect(JSON.stringify(report.payment)).not.toContain('private-destination')
})

test('declines beneficiary enrichment when the saved financial binding differs', () => {
  const mismatched = { ...record, financialContext: { ...payment, amountMinor: 50050 } }
  const report = combinedPresentation(mismatched, savedFinancial)
  expect(report.amount).toBe('₹500.50')
  expect(JSON.stringify(report.payment)).not.toContain('Demo Shop')
})

test('shows only report-safe audio details and does not infer that untranscribed audio was clear', () => {
  const report = incidentPresentation({
    kind: 'audio', id, createdAt, latestAnalysis: {
      id: assessmentId, metadata: { durationSeconds: 5.2, sampleRate: 16000 },
      transcription: { status: 'inconclusive', reason: 'Words could not be established.', transcript: 'private recording text' },
      syntheticVoice: { status: 'unavailable' }, qualityFindings: ['mostly_quiet'],
    },
  })
  expect(report.coverage[0].status).toBe('inconclusive')
  expect(report.groups[0].title).toBe('Recording and media quality')
  expect(JSON.stringify(report)).not.toContain('private recording text')
})

test('loads the saved report and exports its original JSON with working print controls', async () => {
  const original = { schemaVersion: 1, assessment: record }
  protectedRequest.mockImplementation(async path => path.endsWith('/report') ? original : savedFinancial)
  const print = vi.spyOn(window, 'print').mockImplementation(() => {})
  visit(`/risk/${id}/report`)
  const article = await screen.findByRole('article', { name: 'Combined Fraud Risk Assessment' })
  const cover = within(article).getByRole('heading', { name: 'Combined Fraud Risk Assessment' }).closest('header')
  expect(cover.textContent).toContain('TG-RISK-AAAAAAAAAA')
  expect(cover.textContent).not.toContain(id)
  expect(await screen.findByText('Demo Shop')).toBeTruthy()
  expect(within(article).getByRole('heading', { name: 'Technical appendix' })).toBeTruthy()
  expect(within(article).getByText(id)).toBeTruthy()
  fireEvent.click(screen.getByRole('button', { name: 'Download JSON' }))
  expect(await screen.findByText('JSON download started.')).toBeTruthy()
  expect(downloadJson).toHaveBeenCalledWith(original, `trustgate-risk-report-${id}.json`)
  fireEvent.click(screen.getByRole('button', { name: 'Print / Save as PDF' }))
  await vi.waitFor(() => expect(print).toHaveBeenCalledOnce())
})

test('shows no export controls when the authorized report lookup fails', async () => {
  protectedRequest.mockRejectedValue({ status: 404 })
  visit(`/risk/${id}/report`)
  expect(await screen.findByRole('alert')).toBeTruthy()
  expect(screen.queryByRole('button', { name: 'Download JSON' })).toBeNull()
})

test('renders a verification report from persisted audit events with JSON and print controls', async () => {
  const detail = {
    id,
    purpose: 'incident',
    status: 'confirmed',
    transport: 'demo',
    deliveryStatus: 'demo_available',
    contactId: beneficiaryId,
    contactVersion: 2,
    createdAt,
    expiresAt: '2026-12-10T07:15:00Z',
    simulation: true,
    binding: {
      transactionId: sourceId,
      transactionVersion: 1,
      assessmentId,
      assessmentVersion: 1,
      riskAssessmentId: beneficiaryId,
      snapshotDigest: 'a'.repeat(64),
    },
    financialContext: {
      id: sourceId,
      amountMinor: 12500,
      currency: 'INR',
      beneficiaryName: 'Demo Recipient',
      referenceHint: 'sim-…',
      method: 'simulated_transfer',
      purpose: 'family_support',
      state: 'paused',
      simulation: true,
    },
    timeline: [{
      id: 'e'.repeat(24),
      event: 'verification_confirmed',
      actor: 'contact',
      outcome: 'success',
      reasonCode: 'contact_confirmed',
      createdAt,
    }],
  }
  protectedRequest.mockResolvedValue(detail)
  const print = vi.spyOn(window, 'print').mockImplementation(() => {})
  visit(`/verifications/${id}/report`)

  const article = await screen.findByRole('article', { name: 'Trusted Contact Verification Report' })
  expect(within(article).getByRole('heading', { name: 'Persisted event timeline' })).toBeTruthy()
  expect(within(article).getByText('Contact response recorded')).toBeTruthy()
  expect(within(article).getByText('₹125.00')).toBeTruthy()
  expect(within(article).getByText(/does not authorize or complete a payment/)).toBeTruthy()
  fireEvent.click(screen.getByRole('button', { name: 'Download JSON' }))
  expect(await screen.findByText('JSON download started.')).toBeTruthy()
  expect(downloadVerificationReport).toHaveBeenCalledWith(detail)
  fireEvent.click(screen.getByRole('button', { name: 'Print / Save as PDF' }))
  await vi.waitFor(() => expect(print).toHaveBeenCalledOnce())
})


test('video report preserves actual coverage and limitations without presenting face detection as identity evidence', () => {
  const report = incidentPresentation({
    kind: 'video', id, createdAt, latestAnalysis: {
      id: assessmentId, resultVersion: 1, rulesetVersion: 'phase7-video-1',
      metadata: { durationSeconds: 2, resolution: '320x240' },
      frameSampling: { extractedCount: 4 },
      faceDetection: { detectedFaceCount: 1 },
      videoQuality: { findings: ['The sampled frames have low sharpness.'] },
      visualAnalysis: { status: 'unavailable', finding: 'not_evaluated', message: 'No validated visual model is configured.' },
      audio: { extractionStatus: 'no_audio_track', analysis: { status: 'no_audio_track' } },
      recommendedSafetyActions: ['Verify through a known channel.'],
      limitations: ['No identity verification was performed.'],
    },
  })
  expect(reportTitles.video).toBe('Video Analysis')
  expect(report.coverage.find(item => item.key === 'video').status).toBe('available')
  expect(report.coverage.find(item => item.key === 'synthetic_video').status).toBe('not_evaluated')
  expect(report.coverage.find(item => item.key === 'audio').status).toBe('not_evaluated')
  expect(report.groups).toHaveLength(0)
  expect(JSON.stringify(report)).toContain('No identity verification was performed.')
  expect(report.trace).toContainEqual(['Face detections', 1])
})
