import { lazy, Suspense } from 'react'
import { MotionConfig } from 'motion/react'
import { Link, Route, Routes } from 'react-router-dom'
import { AccountForm, AccountLayout, ProfilePage, SecurityPage } from './pages/AccountPages.jsx'
import { ForgotPasswordPage, ResendVerificationPage, ResetPasswordPage, VerifyEmailPage } from './pages/AuthActionPages.jsx'
import { Guidance, LandingPage, WorkspaceHelp } from './pages/PublicPages.jsx'
import WorkspaceLayout from './components/WorkspaceLayout.jsx'
import { LoadingState } from './components/ui.jsx'

const messages = () => import('./pages/MessagePages.jsx')
const financial = () => import('./pages/FinancialPages.jsx')
const MessageScanner = lazy(() => messages().then(module => ({ default: module.ScanPage })))
const HistoryPage = lazy(() => messages().then(module => ({ default: module.HistoryPage })))
const ReportPage = lazy(() => import('./pages/ReportPage.jsx'))
const IncidentPage = lazy(() => messages().then(module => ({ default: module.IncidentPage })))
const FinancialPage = lazy(() => financial().then(module => ({ default: module.FinancialPage })))
const FinancialAssessmentPage = lazy(() => financial().then(module => ({ default: module.FinancialAssessmentPage })))
const BeneficiariesPage = lazy(() => financial().then(module => ({ default: module.BeneficiariesPage })))
const SimulationHistoryPage = lazy(() => financial().then(module => ({ default: module.SimulationHistoryPage })))
const SimulationDetailPage = lazy(() => financial().then(module => ({ default: module.SimulationDetailPage })))
const AudioScanner = lazy(() => import('./pages/AudioScanner.jsx'))
const VideoScanner = lazy(() =>
  import('./pages/VideoScanner.jsx').then(module => ({ default: module.VideoScannerPage }))
)
const DashboardPage = lazy(() => import('./pages/DashboardPage.jsx'))
const SystemStatusPage = lazy(() => import('./pages/SystemStatusPage.jsx'))
const SecurityAssistantPage = lazy(() => import('./pages/SecurityAssistantPage.jsx'))
const RiskWorkspace = lazy(() => import('./pages/RiskWorkspace.jsx'))
const RiskDetailPage = lazy(() => import('./pages/RiskDetailPage.jsx'))
const verificationPages = () => import('./pages/VerificationPages.jsx')
const ContactsPage = lazy(() => verificationPages().then(module => ({ default: module.ContactsPage })))
const VerificationCenterPage = lazy(() => verificationPages().then(module => ({ default: module.VerificationCenterPage })))
const VerificationTimelinePage = lazy(() => verificationPages().then(module => ({ default: module.VerificationTimelinePage })))
const ContactReviewPage = lazy(() => verificationPages().then(module => ({ default: module.ContactReviewPage })))
const DemoInboxPage = lazy(() => verificationPages().then(module => ({ default: module.DemoInboxPage })))
const VerificationReportPage = lazy(() => import('./pages/VerificationReportPage.jsx'))

export default function App() {
  return (
    <MotionConfig reducedMotion="user"><Suspense fallback={<LoadingState label="Opening page…" />}><Routes>
      <Route index element={<LandingPage />} />
      <Route path="contact-review/:id" element={<ContactReviewPage />} />
      <Route path="demo-inbox" element={<DemoInboxPage />} />
      <Route path="privacy" element={<Guidance kind="privacy" />} />
      <Route path="terms" element={<Guidance kind="terms" />} />
      <Route path="help" element={<Guidance />} />
      <Route element={<AccountLayout />}>
        <Route path="login" element={<AccountForm key="login" />} />
        <Route path="register" element={<AccountForm key="register" registration />} />
        <Route path="forgot-password" element={<ForgotPasswordPage />} />
        <Route path="resend-verification" element={<ResendVerificationPage />} />
        <Route path="verify-email" element={<VerifyEmailPage />} />
        <Route path="reset-password" element={<ResetPasswordPage />} />
        <Route element={<WorkspaceLayout />}>
          <Route path="dashboard" element={<DashboardPage />} />
          <Route path="profile" element={<ProfilePage />} />
          <Route path="security" element={<SecurityPage />} />
          <Route path="status" element={<SystemStatusPage />} />
          <Route path="ai-assistant" element={<SecurityAssistantPage />} />
          <Route path="app-help" element={<WorkspaceHelp />} />
          <Route path="scan" element={<MessageScanner />} />
          <Route path="audio" element={<AudioScanner />} />
          <Route path="video" element={<VideoScanner />} />
          <Route path="risk" element={<RiskWorkspace />} />
          <Route path="risk/:id" element={<RiskDetailPage />} />
          <Route path="risk/:id/report" element={<ReportPage combined />} />
          <Route path="contacts" element={<ContactsPage />} />
          <Route path="verifications" element={<VerificationCenterPage />} />
          <Route path="verifications/:id/report" element={<VerificationReportPage />} />
          <Route path="verifications/:id" element={<VerificationTimelinePage />} />
          <Route path="incidents" element={<HistoryPage />} />
          <Route path="incidents/:id" element={<IncidentPage />} />
          <Route path="reports" element={<HistoryPage reports />} />
          <Route path="reports/:kind/:id" element={<ReportPage />} />
          <Route path="financial" element={<FinancialPage />} />
          <Route path="financial/assessments/:id" element={<FinancialAssessmentPage />} />
          <Route path="beneficiaries" element={<BeneficiariesPage />} />
          <Route path="simulations" element={<SimulationHistoryPage />} />
          <Route path="simulations/:id" element={<SimulationDetailPage />} />
        </Route>
      </Route>
      <Route path="*" element={<main className="isolated-status"><h1>Page not found</h1><Link to="/">Return to TrustGate AI</Link></main>} />
    </Routes></Suspense></MotionConfig>
  )
}
