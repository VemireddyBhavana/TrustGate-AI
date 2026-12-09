import { useRef, useState } from 'react'
import { Link, Navigate, Outlet, useLocation, useNavigate, useOutletContext } from 'react-router-dom'
import useAccount from '../hooks/useAccount.js'
import { registerAccount } from '../services/auth.js'

function message(error, registration = false) {
  if (error?.status === 429) {
    return error.retryAfter > 0 ? `Try again in ${error.retryAfter} seconds.` : 'Too many attempts. Try again shortly.'
  }
  if (error?.status === 401) return 'Email or password is incorrect.'
  if (error?.status === 409) return 'Registration could not be completed. Try signing in or use a different demo email.'
  if (error?.status === 422) return registration
    ? 'Check your name, demo email address, and passphrase requirements.' : 'Check the email address and password format.'
  if (error?.status === 403) return 'Refresh the page and try again.'
  return 'Could not complete the request. Check the local services and try again.'
}

export function AccountLayout() {
  const account = useAccount()
  return (
    <main className="account-shell">
      <Link to="/" className="brand"><span aria-hidden="true" />TrustGate AI</Link>
      <Outlet context={account} />
    </main>
  )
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
        await registerAccount({ ...payload, displayName: data.get('displayName') })
        navigate('/login', { replace: true, state: { registered: true } })
      } else {
        await account.login(payload)
        navigate('/profile', { replace: true })
      }
    } catch (error) {
      setFeedback(message(error, registration))
    } finally {
      submitting.current = false
      setBusy(false)
    }
  }

  if (account.profile) return <Navigate to="/profile" replace />
  return (
    <section className="account-panel" aria-labelledby="account-title">
      <h1 id="account-title">{registration ? 'Create a demo account' : 'Sign in'}</h1>
      {!registration && location.state?.registered && <p role="status">Account created. You can sign in now.</p>}
      {!registration && (account.problem === 'expired' || location.state?.expired) && <p role="status">Your session ended. Sign in again.</p>}
      {feedback && <p className="account-error" role="alert">{feedback}</p>}
      <form className="account-form" onSubmit={submit}>
        {registration && <label>Display name<input name="displayName" autoComplete="name" required maxLength={80} /></label>}
        <label>Demo email<input name="email" type="email" autoComplete="username" required maxLength={254} /></label>
        {registration && <p className="account-help">Use example.com, example.net, or example.org. This address is a login ID and remains unverified.</p>}
        <label htmlFor="account-password">Password</label>
        <div className="password-control">
          <input id="account-password" name="password" type={visible ? 'text' : 'password'} autoComplete={registration ? 'new-password' : 'current-password'} required minLength={registration ? 15 : 1} maxLength={128} />
          <button type="button" aria-label="Show password" aria-pressed={visible} onClick={() => setVisible((value) => !value)}>{visible ? 'Hide' : 'Show'}</button>
        </div>
        {registration && <p className="account-help">Use at least 15 characters. Longer passphrases are welcome.</p>}
        <button type="submit" className="retry-button" disabled={busy}>{busy ? 'Please wait…' : registration ? 'Create account' : 'Sign in'}</button>
      </form>
      <p><Link to={registration ? '/login' : '/register'}>{registration ? 'Sign in instead' : 'Create a demo account'}</Link></p>
    </section>
  )
}

export function ProfilePage() {
  const account = useOutletContext()
  const [busy, setBusy] = useState(false)
  const [feedback, setFeedback] = useState('')
  const profile = account.profile

  async function logout() {
    setBusy(true)
    setFeedback('')
    try {
      await account.logout()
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
    <section className="account-panel" aria-labelledby="profile-title">
      <h1 id="profile-title">Your profile</h1>
      <nav className="scanner-nav" aria-label="Message tools"><Link to="/scan">Scan a message</Link><Link to="/incidents">Incident history</Link></nav>
      <dl className="profile-fields">
        <div><dt>Display name</dt><dd>{profile.displayName}</dd></div>
        <div><dt>Demo email</dt><dd>{profile.email}</dd></div>
        <div><dt>Email ownership</dt><dd>{profile.emailVerified ? 'Verified' : 'Unverified'}</dd></div>
      </dl>
      {feedback && <p role="alert">{feedback}</p>}
      <button className="retry-button" type="button" disabled={busy} onClick={logout}>{busy ? 'Signing out…' : 'Sign out'}</button>
    </section>
  )
}
