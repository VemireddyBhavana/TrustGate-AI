import { afterEach, expect, test, vi } from 'vitest'
import { createAnalysisReport, downloadAnalysisReport } from './services/reports.js'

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
