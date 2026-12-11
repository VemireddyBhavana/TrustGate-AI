import { Activity, ArrowRight, AudioLines, CirclePlus, ClipboardList, History, MessageSquareText, ShieldAlert, Sparkles, UsersRound, Wallet, Video } from 'lucide-react'
import { useReducedMotion } from 'motion/react'
import { Link } from 'react-router-dom'
import { Area, AreaChart, Bar, BarChart, CartesianGrid, Cell, Pie, PieChart, ResponsiveContainer, Tooltip, XAxis, YAxis } from 'recharts'
import usePrivateRead from '../hooks/usePrivateRead.js'
import { Badge, EmptyState, ErrorState, LoadingState, PageHeader, Shortcut } from '../components/ui.jsx'
import { concernLabels } from '../services/risk.js'

const metrics = [
  ['totalAnalyses', 'Completed analyses', Activity, 'cyan'],
  ['messages', 'Message analyses', MessageSquareText, 'cyan'],
  ['audio', 'Audio analyses', AudioLines, 'emerald'],
  ['video', 'Video analyses', Video, 'cyan'],
  ['suspiciousIncidents', 'Incidents with warnings', ShieldAlert, 'amber'],
  ['beneficiaries', 'Active beneficiaries', UsersRound, 'cyan'],
  ['simulatedPayments', 'Simulated payments', Wallet, 'emerald'],
  ['pendingReviews', 'Pending simulation reviews', ClipboardList, 'amber'],
]
const kind = { message: 'Message', audio: 'Audio', video: 'Video', financial: 'Financial' }
const state = { paused: 'Paused', ready_for_review: 'Ready for review', cancelled: 'Cancelled', completed: 'Completed' }
const events = {
  message_analyzed: 'Message analyzed', audio_analyzed: 'Recording analyzed', financial_assessment_completed: 'Financial assessment saved',
  beneficiary_created: 'Beneficiary added', beneficiary_updated: 'Beneficiary updated', beneficiary_archived: 'Beneficiary archived',
  simulation_created: 'Simulated request recorded', simulation_cancelled: 'Simulated request cancelled', payment_request_restricted: 'Simulated request restricted',
  session_revoked: 'Session revoked', reauthentication_succeeded: 'Password confirmed',
}
const colors = ['#38bdf8', '#35e3b0', '#a99df8', '#f6bb68']
const shortDay = new Intl.DateTimeFormat('en', { month: 'short', day: 'numeric', timeZone: 'UTC' })
const readable = (key) => key.replaceAll('_', ' ').replace(/^./, first => first.toUpperCase())
const tooltip = { background: '#152236', color: '#f8fafc', border: '1px solid #33475f', borderRadius: 10 }

function Breakdown({ title, rows, empty, pie = false }) {
  const reduced = useReducedMotion()
  return <section className="account-panel chart-card">
    <h2>{title}</h2>
    {rows.length ? <>
      <div className="chart-frame" role="img" aria-label={`${title} chart`}>
        <ResponsiveContainer width="100%" height="100%" minWidth={0}>
          {pie ? <PieChart><Pie data={rows} dataKey="count" nameKey="label" innerRadius="58%" outerRadius="83%" isAnimationActive={!reduced}>
            {rows.map((row, index) => <Cell key={row.label} fill={colors[index % colors.length]} stroke="none" />)}
          </Pie><Tooltip contentStyle={tooltip} itemStyle={{ color: '#f8fafc' }} /></PieChart>
          : <BarChart data={rows}><CartesianGrid vertical={false} stroke="#243247" /><XAxis dataKey="label" tick={false} /><YAxis allowDecimals={false} tick={{ fill: '#94a3b8', fontSize: 11 }} />
            <Tooltip contentStyle={tooltip} itemStyle={{ color: '#f8fafc' }} /><Bar dataKey="count" name="Incidents" fill={colors[0]} radius={[4, 4, 0, 0]} isAnimationActive={!reduced} /></BarChart>}
        </ResponsiveContainer>
      </div>
      <ul className="chart-legend">{rows.map((row, index) => <li key={row.label}>
        <span className="legend-dot" style={{ background: pie ? colors[index % colors.length] : colors[0] }} />{row.label}<strong>{row.count}</strong>
      </li>)}</ul>
    </> : <EmptyState icon={Activity} title={empty} />}
  </section>
}

function Timeline({ days }) {
  const reduced = useReducedMotion()
  const hasActivity = days.some(day => day.audio || day.message || day.video || day.financial)
  return <section className="account-panel chart-card timeline-card">
    <header><h2>Analysis activity</h2><p className="account-help">Last 14 days · UTC</p></header>
    {hasActivity ? <>
      <div className="chart-frame timeline-frame" role="img" aria-label="Completed analyses by day">
        <ResponsiveContainer width="100%" height="100%" minWidth={0}>
          <AreaChart data={days} margin={{ left: 0, right: 9, bottom: 0 }}>
            <CartesianGrid vertical={false} stroke="#243247" />
            <XAxis dataKey="day" tickFormatter={value => shortDay.format(new Date(value))} tick={{ fill: '#94a3b8', fontSize: 11 }} tickLine={false} minTickGap={26} />
            <YAxis allowDecimals={false} width={33} tick={{ fill: '#94a3b8', fontSize: 11 }} />
            <Tooltip labelFormatter={value => shortDay.format(new Date(value))} contentStyle={tooltip} />
            {Object.entries(kind).map(([key, label], index) => <Area key={key} name={label} dataKey={key} type="monotone" stroke={colors[index]} fill={colors[index]} fillOpacity={.11} strokeWidth={2} isAnimationActive={!reduced} />)}
          </AreaChart>
        </ResponsiveContainer>
      </div>
      <ul className="chart-legend">{Object.entries(kind).map(([key, label], index) => <li key={key}><span className="legend-dot" style={{ background: colors[index] }} />{label}</li>)}</ul>
      <details className="chart-values"><summary>View daily counts</summary><ul>{days.map(day => <li key={day.day}>{day.day} &middot; {day.message} messages &middot; {day.audio} audio &middot; {day.video} video &middot; {day.financial} financial</li>)}</ul></details>
    </> : <EmptyState icon={Activity} title="No analysis activity yet"><p>Activity appears here after a completed scan or assessment.</p></EmptyState>}
  </section>
}

function CombinedRisk({ data }) {
  return <section className="account-panel risk-dashboard">
    <header className="panel-heading"><h2>Combined risk assessments</h2>
      <Link to="/risk" className="text-action">Open workspace <ArrowRight size={15} /></Link></header>
    <dl className="risk-context">
      <div><dt>Saved assessments</dt><dd>{data.totalAssessments}</dd></div>
      <div><dt>Require independent review</dt><dd>{data.requiresReview}</dd></div>
      <div><dt>Restricted simulation attempts</dt><dd>{data.restrictedSimulationAttempts}</dd></div>
    </dl>
    <p className="account-help">Saved evidence types: {data.evidenceModalities.map(readable).join(', ') || 'None yet'}</p>
    {data.concerns.length > 0 && <ul className="chart-legend">{data.concerns.map(item =>
      <li key={item.key}>{concernLabels[item.key]} <strong>{item.count}</strong></li>
    )}</ul>}
    {data.recent.length ? <ul className="recent-list">{data.recent.map(item =>
      <li key={item.id}><Link to={`/risk/${item.id}`}>
        <div><strong>{concernLabels[item.concern]}</strong><span>{new Date(item.createdAt).toLocaleString()}</span></div>
      </Link></li>
    )}</ul> : <EmptyState icon={ClipboardList} title="No combined assessments yet" />}
  </section>
}

export default function DashboardPage() {
  const read = usePrivateRead('/dashboard')
  const data = read.data
  const types = data ? [
    { label: 'Messages', count: data.summary.messages },
    { label: 'Audio', count: data.summary.audio },
    { label: 'Video', count: data.summary.video },
  ].filter(item => item.count) : []

  return <>
    <PageHeader title="Security overview" eyebrow="Dashboard" description="Review your analyses, recent activity, and simulated payment requests." action={<button className="secondary-action" type="button" onClick={read.retry}>Refresh activity</button>} />
    <div className="shortcut-grid">
      <Shortcut to="/scan" title="Scan a message" icon={MessageSquareText} accent="cyan">Check wording and links</Shortcut>
      <Shortcut to="/audio" title="Analyze audio" icon={AudioLines} accent="emerald">Review a WAV recording</Shortcut>
      <Shortcut to="/video" title="Analyze video" icon={Video} accent="cyan">Review a consented recording</Shortcut>
      <Shortcut to="/financial" title="Assess a payment" icon={CirclePlus} accent="amber">Review a simulated request</Shortcut>
        <Shortcut to="/risk" title="Combine risk evidence" icon={ShieldAlert} accent="amber">Review saved findings together</Shortcut>
      <Shortcut to="/ai-assistant" title="Explain findings" icon={Sparkles} accent="cyan">Ask about saved analyses</Shortcut>
    </div>
    {read.loading && <div className="dashboard-loading"><LoadingState label="Loading your dashboard…" /><div className="skeleton-row" aria-hidden="true"><span /><span /><span /></div></div>}
    {read.error && <ErrorState retry={read.retry}>Could not load your dashboard. Check the local services and try again.</ErrorState>}
    {data && <>
      <dl className="metrics-grid" aria-label="Workspace statistics">
        {metrics.map(([key, title, Icon, accent]) => <div key={key} className={`metric-card ${accent}`}>
          <span className="tile-icon"><Icon size={20} aria-hidden="true" /></span>
          <dt>{title}</dt><dd>{data.summary[key]}</dd>
        </div>)}
      </dl>
      {data.verificationSummary && <section className="account-panel">
        <header className="panel-heading"><h2>Trusted-contact verification</h2>
          <Link className="text-action" to="/verifications">Review requests</Link></header>
        <dl className="risk-context">
          <div><dt>Active contacts</dt><dd>{data.verificationSummary.activeContacts}</dd></div>
          <div><dt>Waiting for response</dt><dd>{data.verificationSummary.pending}</dd></div>
          <div><dt>Confirmed</dt><dd>{data.verificationSummary.confirmed}</dd></div>
          <div><dt>Denied</dt><dd>{data.verificationSummary.denied}</dd></div>
          <div><dt>Expired</dt><dd>{data.verificationSummary.expired}</dd></div>
        </dl>
        <p className="account-help">Counts come from your saved verification requests. Contact confirmation is advisory; only a separate owner action can complete a simulated request.</p>
        <Link to="/contacts">Manage trusted contacts</Link>
      </section>}
      {data.risk && <CombinedRisk data={data.risk} />}
      <div className="dashboard-grid dashboard-charts">
        <Timeline days={data.timeline} />
        <Breakdown title="Analysis mix" rows={types} empty="No analyses saved" pie />
        <Breakdown title="Warning categories" rows={data.indicatorCategories.map(item => ({ label: readable(item.key), count: item.count }))} empty="No warning categories recorded" />
        <Breakdown title="Simulated payment states" rows={data.paymentStates.map(item => ({ label: state[item.key], count: item.count }))} empty="No simulated payments" pie />
      </div>
      <div className="dashboard-grid">
        <section className="account-panel">
          <header className="panel-heading"><h2>Recent incidents</h2><Link className="text-action" to="/incidents">View history <ArrowRight size={15} /></Link></header>
          {data.recentIncidents.length ? <ul className="recent-list">{data.recentIncidents.map(item => <li key={item.id}>
            <Link to={item.kind === 'financial' ? `/financial/assessments/${item.analysisId}` : `/incidents/${item.id}`}>
              <div><strong>{item.label}</strong><span>{kind[item.kind]} · {new Date(item.createdAt).toLocaleDateString()}</span></div>
              {item.requiresReview && <Badge tone="amber">Review</Badge>}
            </Link>
          </li>)}</ul> : <EmptyState icon={ClipboardList} title="No incidents yet" />}
        </section>
        <section className="account-panel">
          <header className="panel-heading"><h2>Security activity</h2><History size={20} aria-hidden="true" /></header>
          {data.activity.length ? <ul className="recent-list">{data.activity.map(item => <li key={item.id}><div className="activity-entry"><strong>{events[item.event] ?? readable(item.event)}</strong><span>{new Date(item.createdAt).toLocaleString()}</span></div></li>)}</ul>
            : <EmptyState icon={History} title="No recorded activity" />}
        </section>
      </div>
    </>}
    <aside className="safety-note"><ShieldAlert size={20} aria-hidden="true" /><p>Under pressure to pay? Pause and verify the request through a contact method you already trust.</p><Link to="/app-help">Safety guidance</Link></aside>
  </>
}
