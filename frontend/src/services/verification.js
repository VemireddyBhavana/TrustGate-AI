import { apiFetch } from './api.js'

export class VerificationError extends Error {
  constructor(status, code) {
    super(code)
    this.status = status
  }
}

async function publicRequest(path, payload) {
  let response
  try {
    response = await apiFetch(path, {
      method: 'POST',
      credentials: 'omit',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(payload),
      timeout: 7000,
    })
  } catch {
    throw new VerificationError(503, 'backend_unavailable')
  }
  if (!response.ok) {
    const data = await response.json().catch(() => null)
    throw new VerificationError(response.status, data?.error?.code ?? 'verification_unavailable')
  }
  return response.status === 204 ? undefined : response.json()
}

export const previewVerification = (payload) => publicRequest('/public/verification/preview', payload)
export const respondToEnrollment = (payload) => publicRequest('/public/verification/enrollment-response', payload)
export const respondToIncident = (payload) => publicRequest('/public/verification/incident-response', payload)

export async function loadDemoInbox(destination) {
  const query = new URLSearchParams({ destination })
  let response
  try {
    response = await apiFetch(`/public/demo-inbox?${query}`, { credentials: 'omit', timeout: 7000 })
  } catch {
    throw new VerificationError(503, 'backend_unavailable')
  }
  if (!response.ok) {
    const data = await response.json().catch(() => null)
    throw new VerificationError(response.status, data?.error?.code ?? 'verification_unavailable')
  }
  return response.json()
}
