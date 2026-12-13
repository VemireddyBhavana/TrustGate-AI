import { afterEach, expect, test, vi } from 'vitest'
import {
  createAnalysisReport,
  createVerificationReport,
  downloadAnalysisReport,
  downloadVerificationReport,
} from './services/reports.js'
import { verificationPresentation } from './services/reportPresentation.js'

const incident = {
  id: '../incident-42', kind: 'message', source: 'sms', createdAt: '2026-12-09T00:00:00Z',
  rawContent: 'not included',
  latestAnalysis: { signals: [{ code: 'urgency' }], limitations: ['Verify independently.'] },
}

afterEach(() => {
  vi.useRealTimers()
  vi.unstubAllGlobals()
  vi.restoreAllMocks()
})

test('creates a structured report from saved findings without exporting raw incident fields', () => {
  const generatedAt = new Date('2026-12-10T00:00:00.000Z')
  const report = createAnalysisReport(incident, generatedAt)

  expect(report).toMatchObject({
    schemaVersion: 1,
    product: 'TrustGate AI',
    generatedAt: generatedAt.toISOString(),
    incident: { id: incident.id, kind: 'message', source: 'sms', createdAt: incident.createdAt },
    analysis: incident.latestAnalysis,
  })
  expect(report).not.toHaveProperty('rawContent')
  expect(report.note).toMatch(/not identity verification/)
})

test('downloads a locally generated JSON report and revokes its object URL', () => {
  const NativeURL = URL
  const revoke = vi.fn()
  let downloadedFile
  vi.stubGlobal('URL', class extends NativeURL {
    static createObjectURL(file) { downloadedFile = file; return 'blob:report-fixture' }
    static revokeObjectURL(url) { revoke(url) }
  })
  vi.useFakeTimers()
  const click = vi.spyOn(HTMLAnchorElement.prototype, 'click').mockImplementation(function () {
    expect(this.download).toBe('trustgate-message-report-___incident-42.json')
  })

  downloadAnalysisReport(incident)

  expect(downloadedFile.type).toBe('application/json')
  expect(click).toHaveBeenCalledOnce()
  expect(document.querySelector('a[download]')).toBeNull()
  vi.runAllTimers()
  expect(revoke).toHaveBeenCalledWith('blob:report-fixture')
})

test('rejects incomplete incident data instead of creating a success-shaped report', () => {
  expect(() => createAnalysisReport({ id: 'missing-analysis' })).toThrow('An analyzed incident is required.')
})

test('financial report keeps the exact simulated amount and omits beneficiary identity fields', () => {
  const financial = {
    ...incident,
    kind: 'financial',
    latestAnalysis: {
      payment: { amountMinor: 1050, currency: 'INR', method: 'simulated_transfer', purpose: 'other',
        beneficiaryId: 'owner-beneficiary', beneficiaryName: 'Synthetic recipient', referenceHint: 'sim-…' },
    },
  }
  expect(createAnalysisReport(financial).analysis.payment).toEqual({
    amountMinor: 1050, currency: 'INR', method: 'simulated_transfer', purpose: 'other',
  })
})

test('verification JSON contains only the persisted event timeline and safe binding context', () => {
  const record = {
    id: 'a'.repeat(24),
    purpose: 'incident',
    status: 'confirmed',
    transport: 'demo',
    deliveryStatus: 'demo_available',
    simulation: true,
    contactId: 'b'.repeat(24),
    contactVersion: 2,
    createdAt: '2026-12-10T00:00:00.000Z',
    expiresAt: '2026-12-10T00:15:00.000Z',
    token: 'secret-capability',
    destination: 'private@example.test',
    binding: { transactionId: 'c'.repeat(24), snapshotDigest: 'a'.repeat(64) },
    financialContext: {
      id: 'c'.repeat(24), amountMinor: 12500, currency: 'INR', beneficiaryName: 'Demo Recipient',
      referenceHint: 'sim-…', state: 'paused', simulation: true, recipientReference: 'private-destination',
    },
    timeline: [{
      id: 'd'.repeat(24), event: 'verification_confirmed', actor: 'contact',
      outcome: 'success', reasonCode: 'contact_confirmed', createdAt: '2026-12-10T00:01:00.000Z',
    }],
  }
  const generatedAt = new Date('2026-12-10T01:00:00.000Z')
  const report = createVerificationReport(record, generatedAt)
  const serialized = JSON.stringify(report)

  expect(report).toMatchObject({
    schemaVersion: 1,
    generatedAt: generatedAt.toISOString(),
    verification: { id: record.id, status: 'confirmed', simulation: true },
    timeline: [{ event: 'verification_confirmed', actor: 'contact' }],
  })
  expect(serialized).not.toContain('secret-capability')
  expect(serialized).not.toContain('private@example.test')
  expect(serialized).not.toContain('private-destination')
  expect(report.note).toMatch(/advisory/)
})

test('downloads a locally generated verification JSON report', async () => {
  const record = {
    id: 'a'.repeat(24),
    purpose: 'incident',
    status: 'confirmed',
    transport: 'demo',
    deliveryStatus: 'demo_available',
    createdAt: '2026-12-10T00:00:00.000Z',
    timeline: [],
  }
  const NativeURL = URL
  let downloadedFile
  vi.stubGlobal('URL', class extends NativeURL {
    static createObjectURL(file) { downloadedFile = file; return 'blob:verification-report' }
    static revokeObjectURL() {}
  })
  const click = vi.spyOn(HTMLAnchorElement.prototype, 'click').mockImplementation(function () {
    expect(this.download).toBe(`trustgate-verification-report-${record.id}.json`)
  })

  downloadVerificationReport(record)

  expect(downloadedFile.type).toBe('application/json')
  expect(JSON.parse(await downloadedFile.text()).verification.id).toBe(record.id)
  expect(click).toHaveBeenCalledOnce()
})

test('enrollment report treats absent financial context as not applicable', () => {
  const report = verificationPresentation({
    id: 'a'.repeat(24),
    purpose: 'enrollment',
    status: 'confirmed',
    transport: 'demo',
    deliveryStatus: 'demo_available',
    contactId: 'b'.repeat(24),
    contactVersion: 2,
    createdAt: '2026-12-10T00:00:00.000Z',
    expiresAt: '2026-12-10T00:30:00.000Z',
    financialContext: null,
    financialContextStatus: 'not_applicable',
    timeline: [],
  })

  expect(report.limits).toEqual([])
  expect(report.recommendations[0]).toMatch(/24-hour cooling period/)
})
