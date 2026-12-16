import { useCallback, useEffect, useRef, useState } from 'react'
import { AudioLines, Eye, EyeOff, Fingerprint, Layers, LockKeyhole, MessageSquareText, ShieldCheck, UserRound, Video } from 'lucide-react'
import { Link, Navigate, Outlet, useLocation, useNavigate, useOutletContext } from 'react-router-dom'
import useAccount from '../hooks/useAccount.js'
import { completePasswordReset, protectedRequest, registerAccount } from '../services/auth.js'
import {
  beginGoogleSignIn,
  clearFirebaseClientSession,
  linkGoogleAfterPassword,
  prepareFirebaseAuth,
} from '../services/firebase.js'
import { reauthenticateWithGoogle } from '../services/auth.js'
import usePrivateRead from '../hooks/usePrivateRead.js'
import { Badge, Brand, ErrorState, LoadingState, PageHeader, Toast } from '../components/ui.jsx'
import ShieldVisual from '../components/ShieldVisual.jsx'

function message(error, registration = false) {
  if (error?.status === 429) {
    return error.retryAfter > 0 ? `Try again in ${error.retryAfter} seconds.` : 'Too many attempts. Try again shortly.'
  }
  if (error?.status === 401) return 'Email or password is incorrect.'
  if (error?.status === 403 && error.message === 'email_unverified') {
    return 'Verify your email address before signing in. Check your inbox or request another verification email.'
  }
  if (error?.code === 'account_linking_required') return 'This existing account needs a one-time ownership check. Verify the current TrustGate password, or reset it by email before linking Google.'
  if (error?.status === 409) return 'Registration could not be completed. Try signing in or use a different email.'
  if (error?.status === 422) return registration
    ? 'Check your name, email address, and passphrase requirements.' : 'Check the email address and password format.'
  if (error?.status === 403) return 'Refresh the page and try again.'
  return 'Could not complete the request. Check the local services and try again.'
}

export function googleMessage(error) {
  const code = error?.code
  if (code === 'auth/popup-closed-by-user' || code === 'auth/cancelled-popup-request') {
    return 'Google sign-in was canceled. Try again when you are ready.'
  }
  if (code === 'auth/popup-blocked') return 'Allow popups for localhost, then try Google sign-in again.'
  if (code === 'auth/unauthorized-domain') return 'This address is not authorized in Firebase Authentication.'
  if (code === 'auth/auth-domain-config-required') return 'Firebase is missing its authentication domain configuration.'
  if (code === 'auth/operation-not-allowed') return 'Google sign-in is not enabled for this Firebase project.'
  if (code === 'auth/invalid-oauth-client-id') return 'Firebase rejected the Google OAuth client configuration.'
  if (code === 'auth/network-request-failed') return 'Google sign-in could not reach Firebase. Check the network and try again.'
  if (code === 'auth/internal-error') return 'Firebase could not complete the Google sign-in callback. Check the Google OAuth redirect configuration.'
  if (code === 'auth/account-exists-with-different-credential') return 'This Google address already uses a password account. Enter that account’s password to link Google.'
  if (code === 'account_linking_required') return 'An existing TrustGate profile matches this verified Google address. Verify its current password, or reset it by email before linking Google.'
  if (code === 'firebase_identity_conflict') return 'This TrustGate account is linked to a different Firebase identity. Sign in with its original method or use account recovery.'
  if (error?.status === 401) return 'TrustGate AI could not verify the Google sign-in. Try again; if it repeats, report this error without sharing your token.'
  if (error?.status === 429) return error.retryAfter > 0
    ? `Too many Google sign-in attempts. Try again in ${error.retryAfter} seconds.`
    : 'Too many Google sign-in attempts. Try again shortly.'
  if (error?.status === 403) return 'Google sign-in was blocked by a security check. Refresh the page and try again.'
  if (error?.status === 503) return 'Google authentication is temporarily unavailable. Try again shortly.'
  if (typeof code === 'string' && /^[A-Za-z0-9_./-]{1,80}$/.test(code)) {
    return `Google sign-in failed (${code}). Check the Firebase Google sign-in settings and try again.`
  }
  if (Number.isInteger(error?.status)) {
    return `Google sign-in failed (HTTP ${error.status}). Refresh the page and try again.`
  }
  if (typeof error?.name === 'string' && /^[A-Za-z][A-Za-z0-9]{0,39}$/.test(error.name)) {
    return `Google sign-in failed (${error.name}). Refresh the page and try again.`
  }
  return 'Google sign-in failed (unknown_error). Refresh the page and try again.'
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
  const [googleReady, setGoogleReady] = useState(false)
  const [googleProblem, setGoogleProblem] = useState('')
  const [pendingGoogleCredential, setPendingGoogleCredential] = useState(null)
  const [pendingGoogleToken, setPendingGoogleToken] = useState('')
  const [linkEmail, setLinkEmail] = useState(location.state?.email ?? '')
  const [resetFeedback, setResetFeedback] = useState('')
  const [resetRetryable, setResetRetryable] = useState(false)
  const resetState = useRef('')
  const resetStarted = useRef(false)
  const linkingGoogle = Boolean(pendingGoogleCredential || pendingGoogleToken)
  const resetRecoveryAvailable = Boolean(location.state?.passwordChanged && linkingGoogle)
  const hasResetCallback = new URLSearchParams(location.search).get('passwordReset') === '1'

  useEffect(() => {
    let active = true
    prepareFirebaseAuth().then(() => {
      if (active) setGoogleReady(true)
    }).catch(() => {
      if (active) setGoogleProblem('Google sign-in is not configured. Email and password sign-in remain available.')
    })
    return () => { active = false }
  }, [])

  const finishPasswordReset = useCallback(async () => {
    try {
      await completePasswordReset(resetState.current)
      resetState.current = ''
      setResetRetryable(false)
      await account.restore()
      setResetFeedback('Password reset completed. Existing TrustGate AI sessions were signed out. Sign in with your new password.')
      navigate('/login', { replace: true, state: { passwordChanged: true } })
    } catch (error) {
      if (error?.status === 404) {
        resetState.current = ''
        setResetRetryable(false)
        setResetFeedback('This password-reset link is invalid, expired, or already used. Request a new reset email and use the latest link.')
        return
      }
      setResetRetryable(true)
      setResetFeedback('TrustGate could not complete the session security update. Retry when the service is available.')
    }
  }, [account, navigate])

  useEffect(() => {
    if (!hasResetCallback || resetStarted.current) return
    resetStarted.current = true
    resetState.current = new URLSearchParams(location.hash.slice(1)).get('state') ?? ''
    window.history.replaceState(window.history.state, '', location.pathname)
    if (!resetState.current) {
      setResetFeedback('Firebase returned without a session update receipt. Sign in again to refresh this browser session.')
      setResetRetryable(false)
      return
    }
    void finishPasswordReset()
  }, [finishPasswordReset, hasResetCallback, location.hash, location.pathname, location.search])

  async function submit(event) {
    event.preventDefault()
    if (submitting.current) return
    submitting.current = true
    setBusy(true)
    setFeedback('')
    const data = new FormData(event.currentTarget)
    const payload = { email: data.get('email'), password: data.get('password') }
    const confirmPassword = data.get('confirmPassword')
    event.currentTarget.elements.password.value = ''
    if (event.currentTarget.elements.confirmPassword) {
      event.currentTarget.elements.confirmPassword.value = ''
    }
    if (registration && !linkingGoogle && payload.password !== confirmPassword) {
      setFeedback('The passphrases do not match.')
      submitting.current = false
      setBusy(false)
      return
    }
    try {
      if (linkingGoogle) {
        if (pendingGoogleCredential) {
          const linked = await linkGoogleAfterPassword(
            payload.email,
            payload.password,
            pendingGoogleCredential,
          )
          try {
            await account.loginGoogle(linked.idToken)
          } catch (error) {
            if (error?.code !== 'account_linking_required') throw error
            setPendingGoogleCredential(null)
            setPendingGoogleToken(linked.idToken)
            await account.migrateGoogle(
              linked.idToken,
              resetRecoveryAvailable ? undefined : payload.password,
            )
          }
        } else {
          await account.migrateGoogle(
            pendingGoogleToken,
            resetRecoveryAvailable ? undefined : payload.password,
          )
        }
        setPendingGoogleCredential(null)
        setPendingGoogleToken('')
        await clearFirebaseClientSession()
        navigate('/dashboard', { replace: true })
        return
      }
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

  async function googleSignIn() {
    if (submitting.current || !googleReady) return
    submitting.current = true
    setBusy(true)
    setFeedback('')
    setPendingGoogleCredential(null)
    setPendingGoogleToken('')
    try {
      const popup = beginGoogleSignIn()
      const { idToken, email } = await popup
      if (email) setLinkEmail(email)
      try {
        await account.loginGoogle(idToken)
      } catch (error) {
        await clearFirebaseClientSession()
        if (error?.code === 'account_linking_required') {
          setPendingGoogleToken(idToken)
          setFeedback(googleMessage(error))
          return
        }
        throw error
      }
      await clearFirebaseClientSession()
      navigate('/dashboard', { replace: true })
    } catch (error) {
      if (error?.pendingGoogleCredential) {
        setPendingGoogleCredential(error.pendingGoogleCredential)
        setLinkEmail(error?.customData?.email ?? '')
      }
      setFeedback(googleMessage(error))
    } finally {
      submitting.current = false
      setBusy(false)
    }
  }

  if (account.profile && !hasResetCallback) return <Navigate to="/dashboard" replace />
  return (
    <main className="auth-page">
      <aside className="auth-cover" aria-label="TrustGate AI">
        <Brand />
        <h2>Stop Fraud Before Money Is <span className="brand-ai">Transferred.</span></h2>
        <p>An AI-powered cybersecurity platform that analyzes messages, calls, videos and payments to keep you and your money safe.</p>
        <ShieldVisual compact />
        <div className="auth-cover-features" aria-label="Platform capabilities">
          <span><MessageSquareText size={18} aria-hidden="true" />Message Fraud Check</span>
          <span><AudioLines size={18} aria-hidden="true" />Audio Analysis</span>
          <span><Video size={18} aria-hidden="true" />Video Verification</span>
          <span><Layers size={18} aria-hidden="true" />Financial Risk Assessment</span>
        </div>
      </aside>
      <div className="auth-main">
        <div className="auth-mobile-brand"><Brand /></div>
    <section className="account-panel" aria-labelledby="account-title">
      <span className="tile-icon"><LockKeyhole size={24} aria-hidden="true" /></span>
      <h1 id="account-title">{linkingGoogle ? 'Link your Google account' : registration ? 'Create an account' : 'Welcome back'}</h1>
      {!linkingGoogle && !registration && <p className="account-help">Sign in to your TrustGate AI account</p>}
      {resetFeedback && <p role={resetState.current ? 'alert' : 'status'}>{resetFeedback}</p>}
      {resetRetryable && resetState.current && <button className="retry-button" type="button" onClick={() => void finishPasswordReset()}>Retry session security update</button>}
      {!registration && new URLSearchParams(location.search).get('emailVerified') === '1' && <p role="status">Email verified by Firebase. You can sign in now.</p>}
      {!registration && location.state?.passwordChanged && <p role="status">
        Password changed. All TrustGate AI sessions were signed out.
      </p>}
      {!registration && location.state?.registered && <p role="status">
        {location.state.verificationEmail === 'requested'
          ? 'Account created. Firebase accepted the verification email request; inbox delivery is not confirmed.'
          : 'Account created. Firebase email sending was unavailable; request another verification email below.'}
      </p>}
      {!registration && (account.problem === 'expired' || location.state?.expired) && <p role="status">Your session ended. Sign in again.</p>}
      {feedback && <p className="account-error" role="alert">{feedback}</p>}
      <form className="account-form" onSubmit={submit}>
        {registration && !linkingGoogle && <label>Display name<input name="displayName" autoComplete="name" required maxLength={80} /></label>}
        <label>{linkingGoogle ? 'Google account email' : 'Email address'}<input name="email" type="email" autoComplete="username" required maxLength={254} value={linkingGoogle ? linkEmail : undefined} defaultValue={!linkingGoogle ? (!registration ? location.state?.email ?? '' : undefined) : undefined} readOnly={linkingGoogle} /></label>
        {linkingGoogle && <p className="account-help">This is a one-time link. Your existing incidents and financial records stay on the same TrustGate profile. {resetRecoveryAvailable ? 'Because you just completed the email reset, the verified reset receipt can authorize this link.' : 'If you cannot access this password, use Forgot password before restarting Google sign-in.'}</p>}
        {registration && !linkingGoogle && <p className="account-help">Firebase sends a verification link to an address you control. Sign-in requires a verified address.</p>}
        {!(linkingGoogle && resetRecoveryAvailable && !pendingGoogleCredential) && <>
          <label htmlFor="account-password">{linkingGoogle ? resetRecoveryAvailable ? 'New Firebase password' : 'Existing account password' : 'Password'}</label>
          <div className="password-control">
            <input id="account-password" name="password" type={visible ? 'text' : 'password'} autoComplete={registration && !linkingGoogle ? 'new-password' : 'current-password'} required={!resetRecoveryAvailable || Boolean(pendingGoogleCredential)} minLength={registration && !linkingGoogle ? 15 : 1} maxLength={128} />
            <button type="button" aria-label={visible ? 'Hide password' : 'Show password'} aria-pressed={visible} onClick={() => setVisible((value) => !value)}>{visible ? <EyeOff size={19} /> : <Eye size={19} />}</button>
          </div>
        </>}
        {registration && !linkingGoogle && <>
          <label htmlFor="account-confirm-password">Confirm password</label>
          <input id="account-confirm-password" name="confirmPassword" type={visible ? 'text' : 'password'} autoComplete="new-password" required minLength={15} maxLength={128} />
          <p className="account-help">Use at least 15 characters. Longer passphrases are welcome.</p>
          <label className="consent-check">
            <input name="acceptTerms" type="checkbox" required />
            <span>I acknowledge the <Link to="/privacy">Privacy Policy</Link> and <Link to="/terms">Terms &amp; Limitations</Link> (educational demo only).</span>
          </label>
        </>}
        {(!registration || linkingGoogle) && <div className="account-links">
          <Link to="/forgot-password" state={{ email: linkEmail || location.state?.email }}>Forgot password?</Link>
        </div>}
        <button type="submit" className="retry-button" disabled={busy} aria-busy={busy}>{busy && <span className="spinner" aria-hidden="true" />}{busy ? 'Please wait…' : linkingGoogle ? 'Verify and link Google' : registration ? 'Create account' : 'Sign in'}</button>
      </form>
      {!linkingGoogle && <>
        <div className="google-divider" aria-hidden="true"><span>or</span></div>
        <button className="google-signin" type="button" onClick={() => void googleSignIn()} disabled={busy || !googleReady} aria-busy={busy}>
          <span className="google-mark" aria-hidden="true">G</span>
          {busy && <span className="spinner" aria-hidden="true" />}{busy ? 'Opening Google…' : 'Continue with Google'}
        </button>
      </>}
      {linkingGoogle && <button className="retry-button" type="button" disabled={busy} onClick={() => { setPendingGoogleCredential(null); setPendingGoogleToken(''); setLinkEmail(''); setFeedback(''); void clearFirebaseClientSession() }}>Cancel Google linking</button>}
      {googleProblem && <p className="account-help" role="status">{googleProblem}</p>}
      {!linkingGoogle && <p>{registration ? 'Already have an account? ' : "Don't have an account? "}<Link to={registration ? '/login' : '/register'}>{registration ? 'Sign in instead' : 'Sign up'}</Link></p>}
      {!linkingGoogle && <div className="account-security-note"><ShieldCheck size={18} aria-hidden="true" /><span>Your data is encrypted and protected with industry-standard security.</span></div>}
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
      const profileUpdate = {
        displayName: data.get('name'),
        locale: data.get('locale'),
      }
      if (!event.currentTarget.elements.securityAlertsEnabled.disabled) {
        profileUpdate.securityAlertsEnabled = data.get('securityAlertsEnabled') === 'on'
      }
      await account.updateProfile(profileUpdate)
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
      <PageHeader title="Your profile" description="Manage your account details and language preference." icon={UserRound} />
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
            <label className="settings-toggle"><input type="checkbox" name="securityAlertsEnabled" checked={profile.securityAlertsEnabled} disabled readOnly /> External email alerts are unavailable.</label>
            <p className="account-help">Financial security findings remain visible in your saved assessments and dashboard. No notification email is sent.</p>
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
  const passwordAvailable = account.profile?.authenticationMethods?.includes('password') ?? true
  const googleAvailable = account.profile?.authenticationMethods?.includes('google.com') ?? false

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

  async function reauthenticateGoogle() {
    setBusy(true); setFeedback(''); setSuccess('')
    try {
      await prepareFirebaseAuth()
      const popup = beginGoogleSignIn()
      const { idToken } = await popup
      await reauthenticateWithGoogle(idToken)
      await clearFirebaseClientSession()
      setSuccess('Google confirmed this session for sensitive actions.')
      session.retry()
    } catch (error) {
      setFeedback(googleMessage(error))
    } finally { setBusy(false) }
  }

  async function changePassword(event) {
    event.preventDefault()
    const form = event.currentTarget
    const data = new FormData(form)
    const currentPassword = data.get('currentPassword')
    const newPassword = data.get('newPassword')
    if (newPassword !== data.get('confirmPassword')) {
      setPasswordFeedback('The new passphrases do not match.')
      return
    }
    form.reset()
    setBusy(true); setPasswordFeedback(''); setSuccess('')
    try {
      await protectedRequest('/auth/password/change', {
        method: 'POST', payload: { newPassword, currentPassword },
      })
      await account.restore()
      navigate('/login', { replace: true, state: { passwordChanged: true } })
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
        <h2>Confirm this session</h2>
        {passwordAvailable && <form className="account-form" onSubmit={reauthenticate}>
          <label>Password<input type="password" name="password" autoComplete="current-password" required maxLength={128} /></label>
          <button className="retry-button" disabled={busy}>{busy ? 'Confirming…' : 'Confirm password'}</button>
        </form>}
        {googleAvailable && <button className="google-signin" type="button" disabled={busy} onClick={() => void reauthenticateGoogle()}>
          <span className="google-mark" aria-hidden="true">G</span>
          {busy ? 'Please wait…' : 'Confirm with Google'}
        </button>}
        {feedback && <ErrorState>{feedback}</ErrorState>}
      </section>
      <section className="account-panel">
        <h2>Change password</h2>
        {passwordAvailable ? <>
        <p className="account-help">Enter your current password again to confirm this change. Changing it signs out every active session.</p>
        <form className="account-form" onSubmit={changePassword}>
          <label>Current password<input type="password" name="currentPassword" autoComplete="current-password" required maxLength={128} /></label>
          <label>New passphrase<input type="password" name="newPassword" autoComplete="new-password" required minLength={15} maxLength={128} /></label>
          <label>Confirm new passphrase<input type="password" name="confirmPassword" autoComplete="new-password" required minLength={15} maxLength={128} /></label>
          <button className="retry-button" disabled={busy}>{busy ? 'Updating…' : 'Change password'}</button>
        </form>
        </> : <p className="account-help">This Google account has no Firebase password. Sign in with Google; password changes are available only after a password provider is linked.</p>}
        {passwordFeedback && <ErrorState>{passwordFeedback}</ErrorState>}
      </section>
    </div>
    {success && <Toast onDismiss={() => setSuccess('')}>{success}</Toast>}
  </>
}
