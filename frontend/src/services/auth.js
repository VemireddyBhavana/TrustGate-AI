import { apiFetch } from './api.js'

export class AuthError extends Error {
  constructor(status, code, retryAfter) {
    super(code)
    this.status = status
    this.retryAfter = retryAfter
  }
}

export function sessionCsrf() {
  const prefix = '__Host-tg-csrf='
  return document.cookie.split(';').map((entry) => entry.trim())
    .find((entry) => entry.startsWith(prefix))?.slice(prefix.length)
}

async function request(path, { method = 'GET', payload, formData, csrf, idempotencyKey, headers: extraHeaders, timeout = 7000 } = {}) {
  const headers = {}
  Object.assign(headers, extraHeaders)
  if (csrf) headers['X-CSRF-Token'] = csrf
  if (idempotencyKey) headers['Idempotency-Key'] = idempotencyKey
  if (payload !== undefined) headers['Content-Type'] = 'application/json'
  let response
  try {
    response = await apiFetch(path, {
      method, headers, body: formData ?? (payload === undefined ? undefined : JSON.stringify(payload)), timeout,
    })
  } catch {
    throw new AuthError(503, 'backend_unavailable')
  }
  if (!response.ok) {
    const error = await response.json().catch(() => null)
    throw new AuthError(response.status, error?.error?.code, Number(response.headers.get('Retry-After')))
  }
  if (response.status === 204) return undefined
  try {
    return await response.json()
  } catch {
    throw new AuthError(503, 'unexpected_response')
  }
}

const locked = (work) => navigator.locks ? navigator.locks.request('trustgate-auth', work) : work()
let refreshing

export function loadProfile() {
  return request('/users/me').catch((error) => {
    if (error.status !== 401 || !sessionCsrf()) throw error
    refreshing ??= locked(async () => {
      // Another window may have finished rotating the browser's shared cookies.
      try {
        return await request('/users/me')
      } catch (current) {
        if (current.status !== 401) throw current
      }
      const csrf = sessionCsrf()
      if (!csrf) throw new AuthError(401, 'authentication_required')
      return (await request('/auth/refresh', { method: 'POST', csrf })).profile
    }).finally(() => { refreshing = undefined })
    return refreshing
  })
}

function submitAnonymous(path, payload) {
  return locked(async () => {
    const { csrfToken } = await request('/auth/csrf')
    return request(path, { method: 'POST', payload, csrf: csrfToken })
  })
}

export const registerAccount = (payload) => submitAnonymous('/auth/register', payload)
export const signIn = (payload) => submitAnonymous('/auth/login', payload)
export const verifyEmail = (token) => submitAnonymous('/auth/email/verify', { token })
export const resendEmailVerification = (email) => submitAnonymous('/auth/email/resend', { email })
export const requestPasswordReset = (email) => submitAnonymous('/auth/password/forgot', { email })
export const resetPassword = (token, newPassword) => submitAnonymous('/auth/password/reset', { token, newPassword })
export const signOut = () => locked(() => request('/auth/logout', { method: 'POST', csrf: sessionCsrf() }))

export async function protectedRequest(path, options = {}) {
  if (options.formData && sessionCsrf()) {
    await loadProfile()
  }
  const perform = () => request(path, { ...options, csrf: options.method ? sessionCsrf() : undefined })
  try {
    return await perform()
  } catch (error) {
    if (error.status !== 401 || error.message === 'invalid_credentials' || !sessionCsrf()) throw error
    await loadProfile()
    return perform()
  }
}
