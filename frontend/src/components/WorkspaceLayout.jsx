import { Suspense, useEffect, useRef, useState } from 'react'
import { Activity, AudioLines, ChartNoAxesCombined, Video, ChevronDown, CircleHelp, ClipboardList, LayoutDashboard, LogOut, Menu, MessageSquareText, PanelLeftClose, PanelLeftOpen, ShieldCheck, Sparkles, UserRound, UsersRound, Wallet, X } from 'lucide-react'
import { Link, NavLink, Navigate, Outlet, useLocation, useOutletContext } from 'react-router-dom'
import { Brand, ErrorState, LoadingState } from './ui.jsx'

const navigation = [
  { label: 'Overview', items: [{ to: '/dashboard', label: 'Dashboard', icon: LayoutDashboard }] },
  { label: 'Security tools', items: [
    { to: '/scan', label: 'Message scanner', icon: MessageSquareText },
    { to: '/audio', label: 'Audio scanner', icon: AudioLines },
    { to: '/video', label: 'Video scanner', icon: Video },
    { to: '/financial', label: 'Financial assessment', icon: ChartNoAxesCombined },
    { to: '/risk', label: 'Central risk assessment', icon: ShieldCheck },
    { to: '/ai-assistant', label: 'AI Security Assistant', icon: Sparkles },
  ] },
  { label: 'Financial security', items: [
    { to: '/beneficiaries', label: 'Beneficiaries', icon: UsersRound },
    { to: '/contacts', label: 'Trusted contacts', icon: UsersRound },
    { to: '/verifications', label: 'Independent verification', icon: ShieldCheck },
    { to: '/simulations', label: 'Simulated payments', icon: Wallet },
  ] },
  { label: 'Activity', items: [
    { to: '/incidents', label: 'Incident history', icon: ClipboardList },
    { to: '/reports', label: 'Security reports', icon: ClipboardList },
  ] },
  { label: 'Account', items: [
    { to: '/profile', label: 'Profile', icon: UserRound },
    { to: '/security', label: 'Security settings', icon: ShieldCheck },
    { to: '/status', label: 'System status', icon: Activity },
    { to: '/app-help', label: 'Help', icon: CircleHelp },
  ] },
]

function SideNavigation({ onSelect }) {
  return <nav className="workspace-nav" aria-label="Application">
    {navigation.map(section => <div className="nav-section" key={section.label}>
      <p>{section.label}</p>
      {section.items.map(({ to, label, icon: Icon }) => <NavLink to={to} key={to} onClick={onSelect} title={label}>
        <Icon size={19} aria-hidden="true" /><span>{label}</span>
      </NavLink>)}
    </div>)}
  </nav>
}

function MobileNavigation({ close }) {
  const drawer = useRef(null)
  useEffect(() => {
    const node = drawer.current
    node.showModal()
    return () => node.close()
  }, [])
  return <dialog ref={drawer} className="mobile-drawer" aria-label="Navigation drawer" onCancel={event => { event.preventDefault(); close() }}>
    <div className="drawer-header"><Brand /><button type="button" className="icon-button" aria-label="Close menu" onClick={close}><X size={24} /></button></div>
    <SideNavigation onSelect={close} />
  </dialog>
}

export default function WorkspaceLayout() {
  const account = useOutletContext()
  const location = useLocation()
  const [collapsed, setCollapsed] = useState(false)
  const [drawer, setDrawer] = useState(false)
  const [logoutError, setLogoutError] = useState(false)
  const [leaving, setLeaving] = useState(false)
  const current = navigation.flatMap(group => group.items)
    .find(item => location.pathname === item.to || location.pathname.startsWith(`${item.to}/`))
  const title = current?.label ?? 'Workspace'

  async function logout() {
    setLeaving(true)
    setLogoutError(false)
    try { await account.logout() } catch { setLogoutError(true) } finally { setLeaving(false) }
  }

  if (account.pending) return <main className="isolated-status"><Brand /><LoadingState label="Checking your session…" /></main>
  if (!account.profile && location.pathname === '/status') {
    return <div className="isolated-status"><Brand /><Outlet context={account} /></div>
  }
  if (!account.profile && account.problem && account.problem !== 'expired') {
    return <main className="isolated-status"><Brand /><h1>Workspace unavailable</h1>
      <ErrorState retry={account.restore}>Could not reach your account. <Link to="/status">Check system status</Link>.</ErrorState>
    </main>
  }
  if (!account.profile) return <Navigate to="/login" replace state={{ expired: account.problem === 'expired' }} />

  return <div className={`workspace ${collapsed ? 'workspace-collapsed' : ''}`}>
    <a href="#workspace-content" className="skip-link">Skip to content</a>
    <aside className="workspace-sidebar"><Brand /><SideNavigation />
      <p className="sidebar-footer"><ShieldCheck size={16} aria-hidden="true" /><span>Simulation workspace</span></p>
    </aside>
    <div className="workspace-main">
      <header className="workspace-topbar">
        <div className="workspace-topline">
          <button className="icon-button desktop-sidebar-toggle" type="button" aria-label={collapsed ? 'Expand sidebar' : 'Collapse sidebar'} aria-expanded={!collapsed} onClick={() => setCollapsed(value => !value)}>
            {collapsed ? <PanelLeftOpen size={20} /> : <PanelLeftClose size={20} />}
          </button>
          <button className="icon-button workspace-mobile-toggle" type="button" aria-label="Open workspace menu" aria-expanded={drawer} onClick={() => setDrawer(true)}><Menu size={23} /></button>
          <span>{title}</span>
        </div>
        <details className="account-menu" key={location.pathname}>
          <summary><span className="avatar" aria-hidden="true">{account.profile.displayName.trim().slice(0, 1).toUpperCase()}</span>
            <span className="header-name">{account.profile.displayName}</span><ChevronDown size={16} aria-hidden="true" /></summary>
          <div>
            <Link to="/profile"><UserRound size={17} />Your profile</Link>
            <Link to="/security"><ShieldCheck size={17} />Security settings</Link>
            <button type="button" disabled={leaving} onClick={logout}><LogOut size={17} />{leaving ? 'Signing out…' : 'Sign out'}</button>
          </div>
        </details>
      </header>
      <main id="workspace-content" className="workspace-content">
        {logoutError && <ErrorState>Sign-out could not be confirmed. Try again.</ErrorState>}
        <div key={location.pathname} className="workspace-page"><Suspense fallback={<LoadingState label="Opening workspace page…" />}><Outlet context={account} /></Suspense></div>
      </main>
    </div>
    {drawer && <MobileNavigation close={() => setDrawer(false)} />}
  </div>
}
