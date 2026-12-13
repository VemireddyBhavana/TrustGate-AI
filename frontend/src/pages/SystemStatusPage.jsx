import { Activity, AudioLines, Database, Mail, MessagesSquare, Server, Sparkles, UserCheck, Waves } from 'lucide-react'
import { useOutletContext } from 'react-router-dom'
import { Badge, PageHeader } from '../components/ui.jsx'
import usePrivateRead from '../hooks/usePrivateRead.js'
import useSystemStatus from '../hooks/useSystemStatus.js'

const labels = { online: 'Online', available: 'Available', configured: 'Configured, not tested', synthetic_only: 'Synthetic demo only', unavailable: 'Unavailable', waiting: 'Waiting', checking: 'Checking', timeout: 'Timed out', unknown: 'Unknown' }

function StatusCard({ title, status, children, icon: Icon }) {
  return <section className="account-panel status-card">
    <div className="panel-heading"><span className="tile-icon"><Icon size={21} aria-hidden="true" /></span>
      <Badge tone={status === 'available' || status === 'online' ? 'green' : status === 'unavailable' || status === 'timeout' ? 'amber' : 'neutral'}>{labels[status] ?? status}</Badge></div>
    <h2>{title}</h2><p className="account-help">{children}</p>
  </section>
}

export default function SystemStatusPage() {
  const account = useOutletContext()
  const system = useSystemStatus()
  const sms = usePrivateRead(account.profile ? '/analysis/messages/availability' : null)
  const audio = usePrivateRead(account.profile ? '/analysis/audio/availability' : null)
  const integrations = usePrivateRead(account.profile ? '/system/integrations' : null)
  const privateStatus = (read, value) => !account.profile ? 'Sign in to check' : read.error ? 'unavailable' : value ?? 'checking'
  function refresh() {
    system.retry()
    if (account.profile) { sms.retry(); audio.retry(); integrations.retry() }
  }
  return <>
    <PageHeader title="System status" description="Live service and local model availability." icon={Activity}
      action={<button className="secondary-action" type="button" onClick={refresh}>Check again</button>} />
    <div className="status-grid" aria-live="polite">
      <StatusCard title="Backend API" status={system.backend} icon={Server}>FastAPI health probe.</StatusCard>
      <StatusCard title="MongoDB" status={system.database} icon={Database}>Authenticated, transaction-capable database readiness.</StatusCard>
      <StatusCard title="SMS classification" status={privateStatus(sms, sms.data?.status)} icon={MessagesSquare}>Trained English SMS spam model.</StatusCard>
      <StatusCard title="Audio processing" status={privateStatus(audio, audio.data?.status)} icon={AudioLines}>{audio.data?.reason ?? 'Local WAV processing and acoustic measurement.'}</StatusCard>
      <StatusCard title="FFmpeg and FFprobe" status={privateStatus(audio, audio.data?.decoder?.status)} icon={AudioLines}>Local WAV decoding tools.</StatusCard>
      <StatusCard title="Speech recognition" status={privateStatus(audio, audio.data?.transcription?.status)} icon={Waves}>{audio.data?.transcription?.reason ?? 'Local speech transcription and language evidence.'}</StatusCard>
      <StatusCard title="Synthetic voice" status={privateStatus(audio, audio.data?.syntheticVoice?.status)} icon={Waves}>{audio.data?.syntheticVoice?.reason ?? 'Experimental model availability.'}</StatusCard>
      <StatusCard title="Transactional email" status={privateStatus(integrations, integrations.data?.email?.status)} icon={Mail}>Configured means credentials are present, not that a live send was tested. Provider acceptance, delivery events, recipient-server acceptance and mailbox arrival are separate.</StatusCard>
      <StatusCard title="Trusted-contact delivery" status={privateStatus(integrations, integrations.data?.trustedContacts?.status)} icon={UserCheck}>{integrations.data?.trustedContacts?.mode === 'email'
        ? 'Resend acceptance, signed delivery events, mailbox arrival and the contact response are separate. Email access shows control of that inbox only; it does not independently prove identity.'
        : 'Synthetic inbox only. No real contact email is sent and no real person’s identity is verified in demo mode.'}</StatusCard>
      <StatusCard title="Gemini explanations" status={privateStatus(integrations, integrations.data?.gemini?.status)} icon={Sparkles}>Verify a provider response by requesting an explanation with consent.</StatusCard>
    </div>
  </>
}
