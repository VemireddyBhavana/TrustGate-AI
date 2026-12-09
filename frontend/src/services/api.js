const base = import.meta.env.VITE_API_BASE || '/api/v1'

async function requestStatus(path, signal, allowedStatuses) {
  if (!/^\/(?:[a-zA-Z0-9_-]+\/)*[a-zA-Z0-9_-]+$/.test(base)) {
    throw new Error('The API path must be same-origin.')
  }
  const response = await fetch(`${base}${path}`, {
    headers: { Accept: 'application/json' },
    cache: 'no-store',
    signal: AbortSignal.any([signal, AbortSignal.timeout(3500)]),
  })
  if (!allowedStatuses.includes(response.status)) {
    throw new Error('The API status check could not be completed.')
  }
  return { status: response.status, body: await response.json() }
}

export async function checkHealth(signal) {
  const { body } = await requestStatus('/health', signal, [200])
  if (body?.status !== 'ok' || body.service !== 'trustgate-ai-api') {
    throw new Error('The API returned an unexpected health response.')
  }
}

export async function checkReadiness(signal) {
  const { status, body } = await requestStatus('/ready', signal, [200, 503])
  if (status === 200 && body?.status === 'ready' && body.database === 'available') return 'available'
  if (status === 503 && body?.status === 'unavailable' && body.database === 'unavailable') return 'unavailable'
  throw new Error('The API returned an unexpected readiness response.')
}
