import { useEffect, useId, useRef } from 'react'
import { AlertCircle, ArrowRight, Check, ChevronRight, ShieldCheck, X } from 'lucide-react'
import { Link } from 'react-router-dom'

export function Brand({ className = '' }) {
  return <Link to="/" className={`product-brand ${className}`} aria-label="TrustGate AI home">
    <span className="brand-icon"><ShieldCheck size={23} strokeWidth={2.3} aria-hidden="true" /></span>
    <span>TrustGate<span className="brand-ai"> AI</span></span>
  </Link>
}

export function ActionLink({ to, children, variant = 'primary', arrow = false, ...props }) {
  return <Link to={to} className={`action action-${variant}`} {...props}>{children}{arrow && <ArrowRight size={17} aria-hidden="true" />}</Link>
}

export function PageHeader({ title, description, eyebrow, icon: Icon, action }) {
  return <header className="page-header">
    <div>
      {eyebrow && <p className="eyebrow">{eyebrow}</p>}
      <h1>{Icon && <Icon size={32} aria-hidden="true" />}{title}</h1>
      {description && <p>{description}</p>}
    </div>
    {action}
  </header>
}

export function Badge({ children, tone = 'neutral' }) {
  return <span className={`badge badge-${tone}`}>{children}</span>
}

export function EmptyState({ icon: Icon = ShieldCheck, title, children, action }) {
  return <div className="empty-state">
    <span className="tile-icon"><Icon size={23} aria-hidden="true" /></span>
    <strong>{title}</strong>
    {children && <div className="empty-copy">{children}</div>}
    {action}
  </div>
}

export function LoadingState({ label = 'Loading…' }) {
  return <div role="status" className="loading-state">
    <span className="spinner" aria-hidden="true" /><span>{label}</span>
  </div>
}

export function ErrorState({ children, retry }) {
  return <div role="alert" className="error-state">
    <AlertCircle size={19} aria-hidden="true" />
    <div>{children}</div>
    {retry && <button className="secondary-action" type="button" onClick={retry}>Try again</button>}
  </div>
}

export function Toast({ children, onDismiss }) {
  return <div className="product-toast" role="status">
    <Check size={18} aria-hidden="true" />{children}
    <button className="icon-button" type="button" aria-label="Dismiss notification" onClick={onDismiss}>
      <X size={16} aria-hidden="true" />
    </button>
  </div>
}

export function ConfirmDialog({ title, children, onClose, onConfirm, confirmLabel, busy }) {
  const ref = useRef(null)
  const titleId = useId()
  useEffect(() => {
    const dialog = ref.current
    dialog.showModal()
    return () => dialog.close()
  }, [])
  return <dialog ref={ref} className="product-dialog" aria-labelledby={titleId} onCancel={(event) => {
    event.preventDefault()
    if (!busy) onClose()
  }}>
    <h2 id={titleId}>{title}</h2>
    {children}
    <div className="dialog-actions">
      <button type="button" className="secondary-action" onClick={onClose} disabled={busy}>Go back</button>
      <button type="button" className="retry-button" onClick={onConfirm} disabled={busy}>{confirmLabel}</button>
    </div>
  </dialog>
}

export function Shortcut({ icon: Icon, to, title, children, accent }) {
  return <Link to={to} className={`shortcut ${accent ?? ''}`}>
    <span className="tile-icon"><Icon size={22} aria-hidden="true" /></span>
    <span><strong>{title}</strong><span>{children}</span></span><ChevronRight size={17} aria-hidden="true" />
  </Link>
}
