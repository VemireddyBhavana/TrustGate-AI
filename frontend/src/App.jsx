import { Route, Routes } from 'react-router-dom'
import FoundationPage from './pages/FoundationPage.jsx'

export default function App() {
  return (
    <Routes>
      <Route index element={<FoundationPage />} />
      <Route path="*" element={<main className="mx-auto max-w-5xl p-6"><h1>Page not found</h1><a href="/">Return to TrustGate AI</a></main>} />
    </Routes>
  )
}
