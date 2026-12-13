const base = import.meta.env.VITE_API_BASE || '/api/v1'

export async function apiFetch(path, options = {}) {
  if (!/^\/(?:[a-zA-Z0-9_-]+\/)*[a-zA-Z0-9_-]+$/.test(base)) {
    throw new Error('The API path must be same-origin.')
  }
  const timeout = AbortSignal.timeout(options.timeout ?? 3500)
  return fetch(`${base}${path}`, {
    method: options.method,
    body: options.body,
    headers: { Accept: 'application/json', ...options.headers },
    cache: 'no-store',
    credentials: options.credentials ?? 'same-origin',
    signal: options.signal ? AbortSignal.any([options.signal, timeout]) : timeout,
  })
}

async function requestStatus(path, signal, allowedStatuses) {
  const response = await apiFetch(path, { signal })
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
