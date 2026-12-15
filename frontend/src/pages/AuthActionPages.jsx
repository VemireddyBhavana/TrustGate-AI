import { useRef, useState } from 'react'
import { Link, useLocation } from 'react-router-dom'
import { Brand, ErrorState } from '../components/ui.jsx'
import { requestPasswordReset, resendEmailVerification } from '../services/auth.js'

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
  if (error?.status === 401) return 'The email or password is incorrect.'
  if (error?.status === 403 && error.message === 'email_unverified') {
    return 'Verify your email address before signing in. Check your inbox or request another verification email.'
  }
  if (error?.status === 422) return 'Check the address or passphrase and try again.'
  if (error?.status === 403) return 'The security check could not be verified. Refresh the page and try again.'
  return 'The request could not be completed. Check the local services and try again.'
}

export function ForgotPasswordPage() {
  const location = useLocation()
  const submitting = useRef(false)
  const [busy, setBusy] = useState(false)
  const [feedback, setFeedback] = useState('')
  const [complete, setComplete] = useState(false)

  async function submit(event) {
    event.preventDefault()
    if (submitting.current) return
    submitting.current = true
    const form = event.currentTarget
    const email = String(new FormData(form).get('email') ?? '').trim()
    setBusy(true); setFeedback(''); setComplete(false)
    try {
      await requestPasswordReset(email)
      form.reset()
      setComplete(true)
    } catch (error) {
      setFeedback(submitMessage(error))
    } finally {
      submitting.current = false
      setBusy(false)
    }
  }

  return <ActionLayout title="Reset your password" description="Enter the account email. Firebase handles the reset on its hosted page; the response is the same whether or not an account exists.">
    {complete && <p role="status">If an active account exists, Firebase will send a password-reset email. Inbox delivery is not confirmed.</p>}
    {feedback && <ErrorState>{feedback}</ErrorState>}
    {busy && <p role="status" aria-live="polite">Submitting password reset request…</p>}
    <form className="account-form" onSubmit={submit} aria-busy={busy}>
      <label>Email address<input name="email" type="email" autoComplete="email" defaultValue={location.state?.email ?? ''} required maxLength={254} /></label>
      <button type="submit" className="retry-button" disabled={busy}>{busy ? 'Please wait…' : 'Request password reset'}</button>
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
    const formData = new FormData(form)
    const email = String(formData.get('email') ?? '').trim()
    const password = String(formData.get('password') ?? '')
    form.reset()
    setBusy(true); setFeedback(''); setComplete(false)
    try {
      await resendEmailVerification(email, password)
      setComplete(true)
    } catch (error) {
      setFeedback(submitMessage(error))
    } finally {
      setBusy(false)
    }
  }

  return <ActionLayout title="Resend verification email" description="Enter your account password. Firebase will send a new verification link if the address is still unverified.">
    {complete && <p role="status">If the account is unverified, Firebase accepted the verification email request. Inbox delivery is not confirmed.</p>}
    {feedback && <ErrorState>{feedback}</ErrorState>}
    <form className="account-form" onSubmit={submit} aria-busy={busy}>
      <label>Email address<input name="email" type="email" autoComplete="username" defaultValue={location.state?.email ?? ''} required maxLength={254} /></label>
      <label>Password<input name="password" type="password" autoComplete="current-password" required maxLength={128} /></label>
      <button className="retry-button" disabled={busy}>{busy ? 'Please wait…' : 'Resend verification'}</button>
    </form>
  </ActionLayout>
}

export function VerifyEmailPage() {
  return <ActionLayout title="Verify your email" description="Firebase opens its hosted verification page from the email link. After it confirms the address, return here and sign in.">
    <p role="status">Use the latest Firebase verification email. Links can expire or be used only once.</p>
    <p><Link to="/resend-verification">Request a new verification email</Link></p>
  </ActionLayout>
}

export function ResetPasswordPage() {
  return <ActionLayout title="Reset your password" description="Firebase opens its hosted reset page from the email link. Choose the new password there, then return here and sign in.">
    <p role="status">Use the latest Firebase password-reset email. Links can expire or be used only once.</p>
    <p><Link to="/forgot-password">Request a new reset email</Link></p>
  </ActionLayout>
}
