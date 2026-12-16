import { useEffect, useState } from 'react'
import { ArrowDown, ArrowRight, AudioLines, ChevronDown, CircleHelp, ClipboardList, Fingerprint, GitBranch, LockKeyhole, Menu, MessageSquareText, Radio, ScanLine, Shield, ShieldAlert, ShieldCheck, TriangleAlert, UserRoundCheck, Wallet, X } from 'lucide-react'
import { LazyMotion, domAnimation, m } from 'motion/react'
import { Link, useLocation } from 'react-router-dom'
import { ActionLink, Brand } from '../components/ui.jsx'
import ShieldVisual from '../components/ShieldVisual.jsx'

const publicLinks = [
  ['Home', '/'], ['Features', '/#features'], ['How it works', '/#how-it-works'], ['About', '/#about'],
]
const features = [
  { title: 'Message scanner', icon: MessageSquareText, description: 'Check suspicious texts for manipulation, payment requests, and risky link characteristics.', color: 'cyan' },
  { title: 'Social engineering checks', icon: ShieldAlert, description: 'See the wording behind warnings for urgency, impersonation, secrecy, and credential requests.', color: 'emerald' },
  { title: 'Audio analysis', icon: AudioLines, description: 'Record in-browser or upload WAV, then review locally transcribed wording, audio quality, and evidence gaps.', color: 'cyan' },
  { title: 'Financial assessment', icon: Wallet, description: 'Review an INR amount with the linked evidence, check for repeats, and see what needs confirmation.', color: 'emerald' },
  { title: 'Beneficiary checks', icon: UserRoundCheck, description: 'Keep a private simulator recipient list and review new or changed destinations.', color: 'cyan' },
  { title: 'Incident history', icon: ClipboardList, description: 'Return to saved message and recording findings from your own account.', color: 'emerald' },
]
const featurePaths = ['/scan', '/scan', '/audio', '/financial', '/beneficiaries', '/incidents']
const faq = [
  ['What can I check with TrustGate AI?', 'You can scan a message, record with your microphone, or upload a supported WAV recording, then link the saved findings to a simulated INR payment assessment.'],
  ['Does TrustGate AI transfer money?', 'All payment activity takes place in a simulator. The app helps you decide what to verify before acting on a request.'],
  ['Can an analysis verify someone’s identity?', 'Verify the person independently, even when an analysis finds few warning signs. Call a number you already know or contact the organization through an official channel.'],
  ['Which languages can I use?', 'Message rules cover selected English, Hindi, Telugu, and Romanized phrases. Audio supports those language hints. Speech recognition has substantial measured limitations for Hindi and Telugu.'],
  ['What happens to a recording?', 'A browser recording stays in the page until you confirm permission and submit it. Submitted WAV audio is processed locally and temporary media is cleared after normal processing. Your account retains the saved analysis, not the original recording.'],
  ['Can the app detect synthetic voices?', 'The current synthetic-voice detector is unavailable. Speech transcription, waveform measurements, and wording checks each report their own evidence.'],
]

function PublicNav() {
  const [open, setOpen] = useState(false)
  return <header className="public-header">
    <div className="public-width public-bar">
      <Brand />
      <button className="icon-button public-menu-toggle" type="button" aria-expanded={open} aria-controls="public-menu" aria-label={open ? 'Close navigation' : 'Open navigation'} onClick={() => setOpen(value => !value)}>
        {open ? <X size={24} /> : <Menu size={24} />}
      </button>
      <nav id="public-menu" className={`public-menu ${open ? 'menu-open' : ''}`} aria-label="Main navigation" onKeyDown={event => { if (event.key === 'Escape') setOpen(false) }}>
        <div className="public-nav-links">{publicLinks.map(([label, target]) => <Link key={label} to={target} onClick={() => setOpen(false)}>{label}</Link>)}</div>
        <div className="public-nav-actions"><Link to="/login" onClick={() => setOpen(false)}>Sign in</Link><ActionLink to="/register" arrow onClick={() => setOpen(false)}>Get started</ActionLink></div>
      </nav>
    </div>
  </header>
}

function PublicFooter() {
  return <footer className="public-footer"><div className="public-width footer-inner">
    <div><Brand /><p>Built for safer decisions about suspicious requests.</p></div>
    <nav aria-label="Footer navigation">
      {[...publicLinks, ['Privacy', '/privacy'], ['Terms and limitations', '/terms'], ['Help', '/help'], ['Sign in', '/login']].map(([label, target]) => <Link key={label} to={target}>{label}</Link>)}
    </nav>
  </div></footer>
}

function SectionHeader({ label, title, children }) {
  return <header className="section-header">
    {label && <p className="eyebrow">{label}</p>}
    <h2>{title}</h2>{children && <p>{children}</p>}
  </header>
}

export function LandingPage() {
  const { hash } = useLocation()
  useEffect(() => {
    if (!hash) return
    const id = window.requestAnimationFrame(() => document.getElementById(hash.slice(1))?.scrollIntoView())
    return () => window.cancelAnimationFrame(id)
  }, [hash])
  return <>
    <a className="skip-link" href="#public-content">Skip to content</a>
    <PublicNav />
    <main id="public-content">
      <section className="landing-hero public-width" aria-labelledby="hero-title">
        <LazyMotion features={domAnimation}>
          <m.div className="hero-copy" initial={{ opacity: 0, y: 12 }} animate={{ opacity: 1, y: 0 }} transition={{ duration: .45 }}>
            <p className="hero-kicker"><span><ShieldCheck size={15} aria-hidden="true" /></span> AI-assisted fraud prevention</p>
            <h1 id="hero-title">Pause and verify <em>before you act.</em></h1>
            <p className="hero-description">Recognize suspicious messages, analyze suspicious voices and review risky financial requests before taking action.</p>
            <div className="hero-actions">
              <ActionLink to="/register" arrow>Get started</ActionLink>
              <ActionLink to="/login" variant="secondary">Sign in</ActionLink>
              <Link to="/#features" className="action action-secondary">Explore features <ArrowDown size={16} aria-hidden="true" /></Link>
            </div>
          </m.div>
        </LazyMotion>
        <ShieldVisual />
      </section>
      <div className="hero-strip"><div className="public-width">
        <span><LockKeyhole size={18} />Private accounts</span>
        <span><AudioLines size={19} />Local audio analysis</span>
        <span><Wallet size={19} />Simulation-only payments</span>
      </div></div>
      <section id="features" className="public-width public-section">
        <SectionHeader label="Security tools" title="Follow the evidence before you act.">Start with a message or recording. Keep the findings together as you review a suspicious request.</SectionHeader>
        <div className="landing-features">{features.map(({ title, icon: Icon, description, color }, index) => (
          <article key={title} className={`feature-card ${color}`}>
            <span className="tile-icon"><Icon size={24} aria-hidden="true" /></span>
            <h3><Link to={featurePaths[index]}>{title}<ArrowRight size={16} aria-hidden="true" /></Link></h3><p>{description}</p>
          </article>
        ))}</div>
      </section>
      <section id="about" className="public-width public-section scenario-section">
        <SectionHeader label="About TrustGate AI" title="When an emergency feels real.">
          An illustrative scenario. A father gets an urgent call from someone who sounds like his daughter. The caller asks for ₹50,000 and tells him to keep it secret. TrustGate AI helps him recognize the pressure and pause long enough to call her usual number.
        </SectionHeader>
        <ol className="scenario-flow" aria-label="Illustrative emergency request workflow">
          {[
            [Radio, 'Suspicious contact', 'A message or recording asks for help.'],
            [TriangleAlert, 'Urgent request', 'The caller pressures you to send money.'],
            [ScanLine, 'Review the evidence', 'Check wording, audio, and the proposed payment.'],
            [ShieldAlert, 'See the warnings', 'Identify urgency, secrecy, and an unfamiliar recipient.'],
            [ShieldCheck, 'Verify independently', 'Pause and call a number you already trust.'],
          ].map(([Icon, title, note]) => <li key={title}><Icon size={20} aria-hidden="true" /><div><strong>{title}</strong><p>{note}</p></div></li>)}
        </ol>
      </section>
      <section id="how-it-works" className="public-width public-section">
        <SectionHeader label="How it works" title="From suspicious request to informed review." />
        <ol className="steps-grid">
          {[
            ['Submit content', 'Paste a message or upload a recording you have permission to analyze.'],
            ['Analyze evidence', 'TrustGate AI checks the available wording and recording features.'],
            ['Read the findings', 'See the indicators and what remains uncertain.'],
            ['Review the request', 'Check the simulated amount, recipient, and linked evidence before acting.'],
          ].map(([title, copy], index) => <li key={title}><span className="step-token">{index + 1}</span><h3>{title}</h3><p>{copy}</p></li>)}
        </ol>
      </section>
      <section className="public-width public-section">
        <div className="privacy-band">
          <ShieldCheck size={33} aria-hidden="true" />
          <div><h2>Private analysis by design</h2><p>Account-scoped incident history, Argon2id password hashing, revocable sessions, and local audio processing. All payment activity is simulated.</p></div>
          <ActionLink to="/privacy" variant="secondary" arrow>Privacy details</ActionLink>
        </div>
      </section>
      <section className="public-width public-section faq-section">
        <SectionHeader label="Help center" title="Common questions" />
        <div className="faq-list">{faq.map(([question, answer]) => <details key={question}>
          <summary>{question}<ChevronDown size={18} aria-hidden="true" /></summary><p>{answer}</p>
        </details>)}</div>
      </section>
      <section className="public-width public-section">
        <div className="landing-cta"><Shield size={30} aria-hidden="true" /><h2>Make time to check the request.</h2>
          <p>Create an account and start with your first message analysis.</p><ActionLink to="/register" arrow>Get started</ActionLink>
        </div>
      </section>
    </main>
    <PublicFooter />
  </>
}

const info = {
  privacy: {
    title: 'Privacy and data handling', icon: Fingerprint,
    description: 'How your account, messages, recordings, and simulator records are handled.',
    sections: [
      ['Account access', 'Email ownership can be verified when live email is configured. Passwords use Argon2id hashing. Sessions use revocable cookies, and account records are scoped to the signed-in owner.'],
      ['Messages and recordings', 'Saved message results retain bounded evidence and findings. Audio is processed locally as temporary media. Private wording is redacted or withheld before an audio analysis is saved.'],
      ['Retention', 'Saved analysis records use a 90-day retention window. Control space for local recordings by uploading only material you have permission to submit.'],
      ['Payments and recipients', 'Enter fictional recipients for simulator review. TrustGate AI stores simulator values and produces review findings.'],
    ],
  },
  help: {
    title: 'Help and safety guidance', icon: CircleHelp,
    description: 'Practical steps for using TrustGate AI and independently checking suspicious requests.',
    sections: [
      ['Start with the request', 'Copy only the relevant message or use a permissioned 16-bit PCM WAV recording. Remove private codes and unnecessary account details before sharing material.'],
      ['Verify the person', 'If someone pressures you to act immediately, reach the person or organization through a previously known contact number. Keep OTPs, PINs and passwords private.'],
      ['Read evidence and limitations', 'A supported rule can identify suspicious wording. Transcription can mishear words and amounts, and audio measurements cannot establish who spoke.'],
      ['Review simulator requests', 'Check the saved findings and confirm the INR amount and recipient. Requests may remain paused or be restricted. Cancellation requires recent password confirmation.'],
    ],
  },
  terms: {
    title: 'Terms and limitations', icon: ShieldCheck,
    description: 'TrustGate AI is a local educational prototype for reviewing suspicious requests.',
    sections: [
      ['Use for learning and authorized testing', 'Submit only synthetic material or content you have permission to analyze. Do not use the prototype as a substitute for contacting a bank, government agency, or other organization directly.'],
      ['Payments stay simulated', 'The application does not connect to bank, UPI, card, or payment rails. It cannot authorize, reject, or stop a real transfer. Names, balances, beneficiaries, and payment records in the simulator are entered for demonstration and are not verified financial data.'],
      ['Analysis is limited evidence', 'Rules, models, transcription, and optional explanations can be incomplete, inaccurate, unavailable, or unsupported for a language or file. A low-risk result does not establish that a request is safe. The analysis does not identify a person or prove that audio or video is genuine.'],
      ['Demo contact workflow', 'Trusted-contact approval is available only through the visibly synthetic local demo inbox. No external contact email or SMS is sent. The demo response does not independently prove a real person’s identity.'],
      ['Availability and privacy', 'This local prototype may be unavailable or change during development. See the Privacy page for the account, content, and retention behavior implemented in this workspace. Do not publish private reports or media.'],
    ],
  },
}

export function Guidance({ kind = 'help', embedded = false }) {
  const copy = info[kind]
  const Icon = copy.icon
  const Region = embedded ? 'div' : 'main'
  const content = <Region id={embedded ? undefined : 'public-content'} className={embedded ? 'guidance embedded-guidance' : 'public-width guidance'}>
    <header><span className="tile-icon"><Icon size={25} aria-hidden="true" /></span><h1>{copy.title}</h1><p>{copy.description}</p></header>
    <div className="guidance-grid">{copy.sections.map(([title, details]) => <section className="account-panel" key={title}><h2>{title}</h2><p>{details}</p></section>)}</div>
    <Link to={embedded ? '/dashboard' : '/'} className="text-action">{embedded ? 'Back to dashboard' : 'Back to TrustGate AI'} <ArrowRight size={16} /></Link>
  </Region>
  return embedded ? <div>{content}</div> : <><PublicNav />{content}<PublicFooter /></>
}

export function WorkspaceHelp() {
  return <Guidance embedded />
}
