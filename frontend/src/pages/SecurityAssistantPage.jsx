import { useState } from 'react'
import { Link, useSearchParams } from 'react-router-dom'
import { Sparkles } from 'lucide-react'
import { ErrorState, LoadingState, PageHeader } from '../components/ui.jsx'
import usePrivateRead from '../hooks/usePrivateRead.js'
import { protectedRequest } from '../services/auth.js'

const kinds = { message: 'Message', audio: 'Audio', financial: 'Financial assessment' }
const questions = [
  'Why was this message flagged?',
  'What does impersonation mean?',
  'Why should I verify this recipient?',
  'What should I do if someone requests an OTP?',
  'Why is my simulated payment restricted?',
  'What does this audio analysis establish?',
]

function providerLabel(mode) {
  if (mode === 'gemini') return 'Gemini-generated advice'
  if (mode === 'provider_unavailable') return 'Local rule-based explanation · Gemini request unavailable'
  if (mode === 'local_only') return 'Local rule-based explanation'
  return 'Local rule-based explanation · Gemini is unavailable'
}

export default function SecurityAssistantPage() {
  const dashboard = usePrivateRead('/dashboard')
  const [search] = useSearchParams()
  const [selectedId, setSelectedId] = useState(null)
  const [question, setQuestion] = useState('')
  const [language, setLanguage] = useState('en')
  const [consent, setConsent] = useState(false)
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')
  const [turns, setTurns] = useState([])
  const incidents = dashboard.data?.recentIncidents ?? []
  const linkedId = search.get('incident')
  const incidentId = selectedId ?? (/^[a-f0-9]{24}$/i.test(linkedId ?? '') ? linkedId : '')
  const selected = incidents.find((item) => item.id === incidentId)
  const sourceLink = selected?.kind === 'financial'
    ? `/financial/assessments/${selected.analysisId}`
    : selected ? `/incidents/${selected.id}` : null

  async function submit(event) {
    event.preventDefault()
    const prompt = question.trim()
    if (busy || (!prompt && !incidentId)) return
    setBusy(true)
    setError('')
    try {
      const explanation = await protectedRequest('/ai/explanations', {
        method: 'POST',
        payload: { incidentId: incidentId || null, consent, question: prompt || null, language },
        timeout: 35_000,
      })
      setTurns(previous => [...previous, { prompt: prompt || 'Explain the saved findings.', explanation }].slice(-10))
      setQuestion('')
      setConsent(false)
    } catch (failure) {
      setError(failure?.status === 404
        ? 'That saved analysis is unavailable.'
        : failure?.status === 429
          ? 'Too many explanation requests. Wait and try again.'
          : 'Could not create an explanation. Check the service status and retry.')
    } finally {
      setBusy(false)
    }
  }

  return <>
    <PageHeader title="AI Security Assistant" icon={Sparkles}
      description="Ask about scam prevention or add a saved analysis for context." />
    {dashboard.loading && <LoadingState label="Loading your saved analyses…" />}
    {dashboard.error && <ErrorState retry={dashboard.retry}>Could not load your saved analyses. You can still ask for general guidance.</ErrorState>}
    <div role="log" aria-label="Assistant conversation" className="assistant-conversation">
      {turns.map(({ prompt, explanation }, index) => <article className="account-panel assistant-turn" key={index}>
        <p className="assistant-question">{prompt}</p>
        <p className="account-help">{providerLabel(explanation.mode)}</p>
        <h2>{explanation.summary}</h2>
        <p>{explanation.explanation}</p>
        <h3>What to do next</h3>
        <ul>{explanation.nextSteps.map((step, stepIndex) => <li key={stepIndex}>{step}</li>)}</ul>
        {!!explanation.limitations.length && <details><summary>Saved analysis limitations</summary>
          <ul>{explanation.limitations.map(note => <li key={note}>{note}</li>)}</ul>
        </details>}
      </article>)}
    </div>
    <section className="account-panel">
      <form className="account-form" onSubmit={submit} aria-busy={busy}>
        <fieldset className="account-form" disabled={busy}>
          <label>Saved analysis (optional)
            <select value={incidentId} onChange={(event) => { setSelectedId(event.target.value); setConsent(false) }}>
              <option value="">General guidance</option>
              {incidentId && !selected && <option value={incidentId}>Linked saved analysis</option>}
              {incidents.map((item) => <option value={item.id} key={item.id}>
                {kinds[item.kind] ?? 'Analysis'} · {new Date(item.createdAt).toLocaleString()}
              </option>)}
            </select>
          </label>
          {sourceLink && <Link to={sourceLink}>Open saved analysis</Link>}
          <div className="assistant-suggestions" aria-label="Suggested questions">
            {questions.map((item) => <button type="button" className="secondary-action" onClick={() => setQuestion(item)} key={item}>{item}</button>)}
          </div>
          <label>Your question
            <textarea name="question" value={question} onChange={(event) => setQuestion(event.target.value)} maxLength={500} rows={3} placeholder="Ask about a warning or a saved finding." />
          </label>
          <label className="settings-toggle">
            <input type="checkbox" checked={consent} onChange={(event) => setConsent(event.target.checked)} />
            I consent to sending minimized saved findings to Google Gemini for this explanation.
          </label>
          {consent && <label>Gemini response language<select value={language} onChange={event => setLanguage(event.target.value)}>
            <option value="en">English</option><option value="hi">Hindi</option><option value="te">Telugu</option>
          </select></label>}
          <p className="account-help">
            The server converts your question to a predefined topic. Gemini receives only that topic and minimized findings with consent. Local guidance is in English. Verify unexpected requests through a channel you already trust.
          </p>
          <button className="retry-button" type="submit" disabled={busy || (!incidentId && !question.trim())}>{busy ? 'Preparing explanation…' : 'Send question'}</button>
        </fieldset>
      </form>
      {busy && <p role="status">Preparing explanation…</p>}
      {error && <ErrorState>{error}</ErrorState>}
    </section>
  </>
}
