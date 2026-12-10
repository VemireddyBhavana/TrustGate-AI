import { useEffect, useRef, useState } from 'react'
import { Link, useLocation, useOutletContext } from 'react-router-dom'
import { Brand, ErrorState } from '../components/ui.jsx'
import {
  requestPasswordReset,
  resendEmailVerification,
  resetPassword,
  verifyEmail,
} from '../services/auth.js'

function ActionLayout({ title, description, children }) {
  return (
    <main className="auth-page">
      <aside className="auth-cover" aria-label="TrustGate AI">
        <Brand />
        <h2>Verify before you act.</h2>
        <p>Keep account recovery separate from suspicious messages and payment requests.</p>
      </aside>
      <div className="auth-main">
        <div className="auth-mobile-brand"><Brand /></div>
        <section className="account-panel" aria-labelledby="account-action-title">
          <h1 id="account-action-title">{title}</h1>
          <p className="account-help">{description}</p>
          {children}
          <p><Link to="/login">Return to sign in</Link></p>
        </section>
      </div>
    </main>
  )
}

function submitMessage(error) {
  if (error?.status === 429) return 'Too many requests. Wait before trying again.'
  if (error?.status === 422) return 'Check the address or passphrase and try again.'
  return 'The request could not be completed. Check the local services and try again.'
}

export function ForgotPasswordPage() {
  const [busy, setBusy] = useState(false)
  const [feedback, setFeedback] = useState('')
  const [complete, setComplete] = useState(false)

  async function submit(event) {
    event.preventDefault()
    const form = event.currentTarget
    const email = new FormData(form).get('email')
    form.reset()
    setBusy(true); setFeedback(''); setComplete(false)
    try {
      await requestPasswordReset(email)
      setComplete(true)
    } catch (error) {
      setFeedback(submitMessage(error))
    } finally {
      setBusy(false)
    }
  }

  return <ActionLayout title="Reset your password" description="Enter the account email. The response is the same whether or not an account exists.">
    {complete && <p role="status">If an active account exists, a reset request was accepted. Email delivery is not confirmed.</p>}
    {feedback && <ErrorState>{feedback}</ErrorState>}
    <form className="account-form" onSubmit={submit}>
      <label>Email address<input name="email" type="email" autoComplete="email" required maxLength={254} /></label>
      <button className="retry-button" disabled={busy}>{busy ? 'Please wait…' : 'Request password reset'}</button>
    </form>
  </ActionLayout>
}

export function ResendVerificationPage() {
  const location = useLocation()
  const [busy, setBusy] = useState(false)
  const [feedback, setFeedback] = useState('')
  const [complete, setComplete] = useState(false)

  async function submit(event) {
    event.preventDefault()
    const form = event.currentTarget
    const email = new FormData(form).get('email')
    form.reset()
    setBusy(true); setFeedback(''); setComplete(false)
    try {
      await resendEmailVerification(email)
      setComplete(true)
    } catch (error) {
      setFeedback(submitMessage(error))
    } finally {
      setBusy(false)
    }
  }

  return <ActionLayout title="Resend verification email" description="If the address belongs to an unverified account, a new link may be sent.">
    {complete && <p role="status">If the account is unverified, the request was accepted. Email delivery is not confirmed.</p>}
    {feedback && <ErrorState>{feedback}</ErrorState>}
    <form className="account-form" onSubmit={submit}>
      <label>Email address<input name="email" type="email" autoComplete="email" defaultValue={location.state?.email ?? ''} required maxLength={254} /></label>
      <button className="retry-button" disabled={busy}>{busy ? 'Please wait…' : 'Resend verification'}</button>
    </form>
  </ActionLayout>
}

export function VerifyEmailPage() {
  const location = useLocation()
  const { profile, restore } = useOutletContext()
  const started = useRef(false)
  const [feedback, setFeedback] = useState('Verifying your email…')
  const [error, setError] = useState('')
  const token = new URLSearchParams(location.hash.slice(1)).get('token')

  useEffect(() => {
    if (!token || started.current) return
    started.current = true
    window.history.replaceState(window.history.state, '', location.pathname)
    verifyEmail(token).then(async (result) => {
      setFeedback(result.welcomeEmail === 'accepted'
        ? 'Email verified. The welcome email was accepted by the provider; inbox delivery is not confirmed.'
        : 'Email verified. The welcome email is not configured or could not be accepted.')
      if (profile) await restore()
    }).catch((failure) => {
      setError(failure?.status === 404
        ? 'This verification link is invalid, expired, or already used.'
        : submitMessage(failure))
    })
  }, [token, location.pathname, profile, restore])

  return <ActionLayout title="Verify your email" description="Verification links are single-use and expire after 24 hours.">
    {error ? <ErrorState>{error}</ErrorState> : <p role="status">{token ? feedback : 'No verification token was found in this link.'}</p>}
    <p><Link to="/resend-verification">Request a new verification email</Link></p>
  </ActionLayout>
}

export function ResetPasswordPage() {
  const location = useLocation()
  const account = useOutletContext()
  const token = new URLSearchParams(location.hash.slice(1)).get('token')
  const [busy, setBusy] = useState(false)
  const [feedback, setFeedback] = useState('')
  const [error, setError] = useState('')

  async function submit(event) {
    event.preventDefault()
    const form = event.currentTarget
    const data = new FormData(form)
    const newPassword = data.get('newPassword')
    if (newPassword !== data.get('confirmPassword')) {
      setError('The passphrases do not match.')
      return
    }
    form.reset()
    setBusy(true); setError(''); setFeedback('')
    try {
      const result = await resetPassword(token, newPassword)
      setFeedback(result.notificationStatus === 'accepted'
        ? 'Password reset complete. The security email was accepted by the provider; inbox delivery is not confirmed.'
        : 'Password reset complete. The security email is not configured or could not be accepted.')
      if (account.profile) await account.restore()
      window.history.replaceState(window.history.state, '', location.pathname)
    } catch (failure) {
      setError(failure?.status === 404
        ? 'This reset link is invalid, expired, or already used.'
        : submitMessage(failure))
    } finally {
      setBusy(false)
    }
  }

  return <ActionLayout title="Choose a new password" description="Use a passphrase of at least 15 characters. Completing a reset signs out all active sessions.">
    {error && <ErrorState>{error}</ErrorState>}
    {feedback && <p role="status">{feedback}</p>}
    {!feedback && (token
      ? <form className="account-form" onSubmit={submit}>
        <label>New passphrase<input type="password" name="newPassword" autoComplete="new-password" required minLength={15} maxLength={128} /></label>
        <label>Confirm passphrase<input type="password" name="confirmPassword" autoComplete="new-password" required minLength={15} maxLength={128} /></label>
        <button className="retry-button" disabled={busy}>{busy ? 'Updating…' : 'Reset password'}</button>
      </form>
      : <p role="alert">No reset token was found in this link. Request a new reset email.</p>)}
  </ActionLayout>
}
