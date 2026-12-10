import { useRef, useState } from 'react'
import { Eye, EyeOff, Fingerprint, LockKeyhole, ShieldCheck, UserRound } from 'lucide-react'
import { Link, Navigate, Outlet, useLocation, useNavigate, useOutletContext } from 'react-router-dom'
import useAccount from '../hooks/useAccount.js'
import { protectedRequest, registerAccount } from '../services/auth.js'
import usePrivateRead from '../hooks/usePrivateRead.js'
import { Badge, Brand, ErrorState, LoadingState, PageHeader, Toast } from '../components/ui.jsx'
import ShieldVisual from '../components/ShieldVisual.jsx'

function message(error, registration = false) {
  if (error?.status === 429) {
    return error.retryAfter > 0 ? `Try again in ${error.retryAfter} seconds.` : 'Too many attempts. Try again shortly.'
  }
  if (error?.status === 401) return 'Email or password is incorrect.'
  if (error?.status === 409) return 'Registration could not be completed. Try signing in or use a different demo email.'
  if (error?.status === 422) return registration
    ? 'Check your name, email address, and passphrase requirements.' : 'Check the email address and password format.'
  if (error?.message === 'email_verification_required') return 'Verify your email address before signing in.'
  if (error?.status === 403) return 'Refresh the page and try again.'
  return 'Could not complete the request. Check the local services and try again.'
}

export function AccountLayout() {
  const account = useAccount()
  return <Outlet context={account} />
}

export function AccountForm({ registration = false }) {
  const account = useOutletContext()
  const navigate = useNavigate()
  const location = useLocation()
  const submitting = useRef(false)
  const [busy, setBusy] = useState(false)
  const [visible, setVisible] = useState(false)
  const [feedback, setFeedback] = useState('')

  async function submit(event) {
    event.preventDefault()
    if (submitting.current) return
    submitting.current = true
    setBusy(true)
    setFeedback('')
    const data = new FormData(event.currentTarget)
    const payload = { email: data.get('email'), password: data.get('password') }
    event.currentTarget.elements.password.value = ''
    try {
      if (registration) {
        const result = await registerAccount({ ...payload, displayName: data.get('displayName') })
        navigate('/login', {
          replace: true,
          state: { registered: true, email: payload.email, verificationEmail: result.verificationEmail },
        })
      } else {
        await account.login(payload)
        navigate('/dashboard', { replace: true })
      }
    } catch (error) {
      setFeedback(message(error, registration))
    } finally {
      submitting.current = false
      setBusy(false)
    }
  }

  if (account.profile) return <Navigate to="/dashboard" replace />
  return (
    <main className="auth-page">
      <aside className="auth-cover" aria-label="TrustGate AI">
        <Brand /><ShieldVisual compact />
        <h2>Take a moment to verify.</h2>
        <p>Review suspicious messages, recordings, and simulated payment requests in one private account.</p>
      </aside>
      <div className="auth-main">
        <div className="auth-mobile-brand"><Brand /></div>
    <section className="account-panel" aria-labelledby="account-title">
      <span className="tile-icon"><LockKeyhole size={24} aria-hidden="true" /></span>
      <h1 id="account-title">{registration ? 'Create a demo account' : 'Sign in'}</h1>
      {!registration && location.state?.passwordChanged && <p role="status">
        Password changed. All sessions were signed out. The security email status is {location.state.notificationStatus ?? 'unavailable'}; inbox delivery is not confirmed.
      </p>}
      {!registration && location.state?.registered && <p role="status">
        {location.state.verificationEmail === 'accepted'
          ? 'Account created. Resend accepted by the email service; inbox delivery is not confirmed.'
          : location.state.verificationEmail === 'failed'
            ? 'Account created, but the email service could not accept verification. Request another email below.'
            : 'Account created. Email sending is not configured; verification can be requested again after setup.'}
      </p>}
      {!registration && (account.problem === 'expired' || location.state?.expired) && <p role="status">Your session ended. Sign in again.</p>}
      {feedback && <p className="account-error" role="alert">{feedback}</p>}
      <form className="account-form" onSubmit={submit}>
        {registration && <label>Display name<input name="displayName" autoComplete="name" required maxLength={80} /></label>}
        <label>Email address<input name="email" type="email" autoComplete="username" required maxLength={254} defaultValue={!registration ? location.state?.email ?? '' : undefined} /></label>
        {registration && <p className="account-help">Use an address you control. Email ownership is verified when live email is configured.</p>}
        <label htmlFor="account-password">Password</label>
        <div className="password-control">
          <input id="account-password" name="password" type={visible ? 'text' : 'password'} autoComplete={registration ? 'new-password' : 'current-password'} required minLength={registration ? 15 : 1} maxLength={128} />
          <button type="button" aria-label={visible ? 'Hide password' : 'Show password'} aria-pressed={visible} onClick={() => setVisible((value) => !value)}>{visible ? <EyeOff size={19} /> : <Eye size={19} />}</button>
        </div>
        {registration && <p className="account-help">Use at least 15 characters. Longer passphrases are welcome.</p>}
        <button type="submit" className="retry-button" disabled={busy}>{busy ? 'Please wait…' : registration ? 'Create account' : 'Sign in'}</button>
      </form>
      <p><Link to={registration ? '/login' : '/register'}>{registration ? 'Sign in instead' : 'Create an account'}</Link></p>
      {!registration && <div className="account-links">
        <Link to="/forgot-password">Forgot password?</Link>
        <Link to="/resend-verification" state={{ email: location.state?.email }}>Resend verification email</Link>
      </div>}
    </section>
      </div>
    </main>
  )
}

export function ProfilePage() {
  const account = useOutletContext()
  const [busy, setBusy] = useState(false)
  const [feedback, setFeedback] = useState('')
  const [saved, setSaved] = useState(false)
  const profile = account.profile

  async function save(event) {
    event.preventDefault()
    const data = new FormData(event.currentTarget)
    setBusy(true)
    setFeedback('')
    setSaved(false)
    try {
      await account.updateProfile({
        displayName: data.get('name'),
        locale: data.get('locale'),
        securityAlertsEnabled: data.get('securityAlertsEnabled') === 'on',
      })
      setSaved(true)
    } catch (error) {
      setFeedback(message(error))
    } finally {
      setBusy(false)
    }
  }

  if (account.pending) return <p role="status">Checking your session…</p>
  if (!profile && account.problem && account.problem !== 'expired') return (
    <section className="account-panel"><h1>Account unavailable</h1><p role="alert">{message(account.problem)}</p><button type="button" className="retry-button" onClick={account.restore}>Try again</button></section>
  )
  if (!profile) return <Navigate to="/login" replace state={{ expired: account.problem === 'expired' }} />
  return (
    <>
      <PageHeader title="Your profile" description="Manage your account details, language, and optional security email alerts." icon={UserRound} />
      <div className="settings-grid">
        <section className="account-panel">
          <h2>Account details</h2>
          <dl className="profile-fields">
            <div><dt>Display name</dt><dd>{profile.displayName}</dd></div>
            <div><dt>Email address</dt><dd>{profile.email}</dd></div>
            <div><dt>Email ownership</dt><dd><Badge tone={profile.emailVerified ? 'green' : 'amber'}>{profile.emailVerified ? 'Verified' : 'Unverified'}</Badge>{!profile.emailVerified && <> · <Link to="/resend-verification" state={{ email: profile.email }}>Resend verification</Link></>}</dd></div>
            {profile.createdAt && <div><dt>Account created</dt><dd>{new Date(profile.createdAt).toLocaleDateString()}</dd></div>}
          </dl>
        </section>
        <section className="account-panel">
          <h2>Edit profile</h2>
          <form className="account-form" key={profile.displayName + profile.locale + profile.securityAlertsEnabled} onSubmit={save}>
            <label>Display name<input name="name" autoComplete="name" defaultValue={profile.displayName} required maxLength={80} /></label>
            <label>Language preference<select name="locale" defaultValue={profile.locale ?? 'en'}><option value="en">English</option><option value="hi">Hindi</option><option value="te">Telugu</option></select></label>
            <label className="settings-toggle"><input type="checkbox" name="securityAlertsEnabled" defaultChecked={profile.securityAlertsEnabled} /> Email me when an eligible financial assessment is paused or restricted.</label>
            <p className="account-help">Requires a verified email and configured mail service. The alert omits payment amount and recipient details.</p>
            <button className="retry-button" disabled={busy}>{busy ? 'Saving…' : 'Save changes'}</button>
          </form>
          {feedback && <ErrorState>{feedback}</ErrorState>}
        </section>
      </div>
      {saved && <Toast onDismiss={() => setSaved(false)}>Profile saved.</Toast>}
    </>
  )
}

export function SecurityPage() {
  const account = useOutletContext()
  const navigate = useNavigate()
  const session = usePrivateRead('/auth/session')
  const [busy, setBusy] = useState(false)
  const [feedback, setFeedback] = useState('')
  const [passwordFeedback, setPasswordFeedback] = useState('')
  const [success, setSuccess] = useState('')

  async function reauthenticate(event) {
    event.preventDefault()
    const form = event.currentTarget
    const password = new FormData(form).get('password')
    form.reset()
    setBusy(true); setFeedback(''); setSuccess('')
    try {
      await protectedRequest('/auth/reauthenticate', { method: 'POST', payload: { password } })
      setSuccess('Password confirmed.')
      session.retry()
    } catch (error) { setFeedback(message(error)) } finally { setBusy(false) }
  }

  async function logout() {
    setBusy(true); setFeedback('')
    try { await account.logout() } catch (error) { setFeedback(message(error)) } finally { setBusy(false) }
  }

  async function changePassword(event) {
    event.preventDefault()
    const form = event.currentTarget
    const data = new FormData(form)
    const newPassword = data.get('newPassword')
    if (newPassword !== data.get('confirmPassword')) {
      setPasswordFeedback('The new passphrases do not match.')
      return
    }
    form.reset()
    setBusy(true); setPasswordFeedback(''); setSuccess('')
    try {
      const result = await protectedRequest('/auth/password/change', {
        method: 'POST', payload: { newPassword },
      })
      await account.restore()
      navigate('/login', { replace: true, state: { passwordChanged: true, notificationStatus: result.notificationStatus } })
    } catch (error) { setPasswordFeedback(message(error)) } finally { setBusy(false) }
  }

  return <>
    <PageHeader title="Security settings" description="Check this session and confirm your password for sensitive actions." icon={Fingerprint} />
    <div className="settings-grid">
      <section className="account-panel">
        <h2>Current browser session</h2>
        {session.loading && <LoadingState label="Checking session…" />}
        {session.error && <ErrorState retry={session.retry}>Could not read this session.</ErrorState>}
        {session.data && <dl className="profile-fields">
          <div><dt>Session expires</dt><dd>{new Date(session.data.expiresAt).toLocaleString()}</dd></div>
          <div><dt>Recent password confirmation</dt><dd>{session.data.recentUntil ? `Valid until ${new Date(session.data.recentUntil).toLocaleTimeString()}` : 'Confirmation required for sensitive changes'}</dd></div>
        </dl>}
        <button className="secondary-action" type="button" disabled={busy} onClick={logout}>Sign out this session</button>
      </section>
      <section className="account-panel">
        <h2>Confirm your password</h2>
        <form className="account-form" onSubmit={reauthenticate}>
          <label>Password<input type="password" name="password" autoComplete="current-password" required maxLength={128} /></label>
          <button className="retry-button" disabled={busy}>{busy ? 'Confirming…' : 'Confirm password'}</button>
        </form>
        {feedback && <ErrorState>{feedback}</ErrorState>}
      </section>
      <section className="account-panel">
        <h2>Change password</h2>
        <p className="account-help">Confirm your current password above first. Changing it signs out every active session.</p>
        <form className="account-form" onSubmit={changePassword}>
          <label>New passphrase<input type="password" name="newPassword" autoComplete="new-password" required minLength={15} maxLength={128} /></label>
          <label>Confirm new passphrase<input type="password" name="confirmPassword" autoComplete="new-password" required minLength={15} maxLength={128} /></label>
          <button className="retry-button" disabled={busy}>{busy ? 'Updating…' : 'Change password'}</button>
        </form>
        {passwordFeedback && <ErrorState>{passwordFeedback}</ErrorState>}
      </section>
    </div>
    {success && <Toast onDismiss={() => setSuccess('')}>{success}</Toast>}
  </>
}
