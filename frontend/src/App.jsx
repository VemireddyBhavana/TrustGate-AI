import { Route, Routes } from 'react-router-dom'
import { AccountForm, AccountLayout, ProfilePage } from './pages/AccountPages.jsx'
import AudioScanner from './pages/AudioScanner.jsx'
import FoundationPage from './pages/FoundationPage.jsx'
import {
  BeneficiariesPage, FinancialAssessmentPage, FinancialPage, SimulationDetailPage, SimulationHistoryPage,
} from './pages/FinancialPages.jsx'
import { HistoryPage, IncidentPage, MessageAccess, ScanPage } from './pages/MessagePages.jsx'

export default function App() {
  return (
    <Routes>
      <Route index element={<FoundationPage />} />
      <Route element={<AccountLayout />}>
        <Route path="login" element={<AccountForm key="login" />} />
        <Route path="register" element={<AccountForm key="register" registration />} />
        <Route path="profile" element={<ProfilePage />} />
        <Route element={<MessageAccess />}>
          <Route path="scan" element={<ScanPage />} />
          <Route path="audio" element={<AudioScanner />} />
          <Route path="incidents" element={<HistoryPage />} />
          <Route path="incidents/:id" element={<IncidentPage />} />
          <Route path="financial" element={<FinancialPage />} />
          <Route path="financial/assessments/:id" element={<FinancialAssessmentPage />} />
          <Route path="beneficiaries" element={<BeneficiariesPage />} />
          <Route path="simulations" element={<SimulationHistoryPage />} />
          <Route path="simulations/:id" element={<SimulationDetailPage />} />
        </Route>
      </Route>
      <Route path="*" element={<main className="mx-auto max-w-5xl p-6"><h1>Page not found</h1><a href="/">Return to TrustGate AI</a></main>} />
    </Routes>
  )
}
