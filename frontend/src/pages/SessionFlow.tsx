import { useState } from 'react'
import { Link, useNavigate, useParams } from 'react-router-dom'
import { useApp } from '../context/AppContext'
import { errorMessage } from '../lib/api'
import { useApi, useDocumentTitle, useLoader } from '../lib/hooks'
import type { SessionState, SafetyQuestion, SafetyResult } from '../lib/types'
import { Badge, Disclaimer, Icon, Spinner } from '../components/ui'
import { ReportView } from '../components/ReportView'

const STAGE_INDEX: Record<string, number> = {
  understanding: 0,
  partner_a: 1,
  partner_b: 2,
  analysis: 3,
  report: 4,
}

function StageBar({ stage, names }: { stage: string; names: [string, string] }) {
  const labels = ['Check-in', `${names[0]} speaks`, `${names[1]} speaks`, 'Report']
  const current = STAGE_INDEX[stage] ?? 0
  return (
    <div className="flex items-center gap-1.5">
      {labels.map((label, index) => (
        <div key={label} className="flex flex-1 flex-col gap-1.5">
          <span
            className={`h-1.5 rounded-full transition ${
              index < current ? 'bg-mint-400' : index === current ? 'bg-mint-600' : 'bg-mint-100'
            }`}
          />
          <span
            className={`hidden text-[10px] font-medium sm:block ${
              index === current ? 'text-mint-700' : 'text-ink-400'
            }`}
          >
            {label}
          </span>
        </div>
      ))}
    </div>
  )
}

function Handoff({
  name,
  onContinue,
  children,
}: {
  name: string
  onContinue: () => void
  children: React.ReactNode
}) {
  return (
    <div className="card mx-auto max-w-lg p-8 text-center rise-in">
      <span className="mx-auto flex h-16 w-16 items-center justify-center rounded-3xl bg-mint-100 text-xl font-bold text-mint-700">
        {name.slice(0, 1).toUpperCase()}
      </span>
      <h2 className="mt-5 text-2xl">Pass the device to {name}</h2>
      <p className="mt-2 text-sm leading-relaxed text-ink-500">{children}</p>
      <button type="button" className="btn-primary mt-6 w-full" onClick={onContinue}>
        I'm {name} — continue
        <Icon name="arrow" className="h-4 w-4" />
      </button>
      <p className="mt-4 text-xs text-ink-400">
        Only the person speaking should see the questions.
      </p>
    </div>
  )
}

export function SessionFlow() {
  const { roomId, sessionId } = useParams()
  const api = useApi()
  const navigate = useNavigate()
  const { activeProfile, partner, profiles, switchProfile } = useApp()
  const state = useLoader(() => api<SessionState>(`/sessions/${sessionId}`), [api, sessionId])
  const safetyQuestions = useLoader(
    () => api<{ questions: SafetyQuestion[] }>('/safety/questions'),
    [api],
  )

  const [safetyAnswers, setSafetyAnswers] = useState<Record<string, boolean>>({})
  const [safetyResult, setSafetyResult] = useState<SafetyResult | null>(null)
  const [consentChoice, setConsentChoice] = useState<boolean | null>(null)
  const [answerText, setAnswerText] = useState('')
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState<string | null>(null)
  const [confirmEnd, setConfirmEnd] = useState(false)
  const [comprehensionText, setComprehensionText] = useState('')
  const [comprehensionDone, setComprehensionDone] = useState(false)

  useDocumentTitle('Session')

  if (state.loading) {
    return (
      <div className="flex h-64 items-center justify-center text-mint-600">
        <Spinner className="h-7 w-7" />
      </div>
    )
  }
  if (!state.data) {
    return (
      <div className="card p-8 text-center">
        <p className="text-sm text-ink-500">{state.error ?? 'Session not found.'}</p>
        <Link to={`/rooms/${roomId}`} className="btn-secondary mt-4">
          Back to room
        </Link>
      </div>
    )
  }

  const data = state.data
  const session = data.session
  const firstSpeaker = profiles.find((profile) => profile.id === session.first_speaker_id)
  const secondSpeaker = profiles.find((profile) => profile.id === session.second_speaker_id)
  const names: [string, string] = [
    firstSpeaker?.display_name ?? 'Partner 1',
    secondSpeaker?.display_name ?? 'Partner 2',
  ]
  const activeSpeaker = profiles.find((profile) => profile.id === data.active_speaker_id)
  const questions = session.questions ?? []
  const consent = consentChoice ?? data.consent.mine
  const pending = questions.filter((question) => question.status === 'pending')
  const currentQuestion = pending[0]
  const answered = questions.filter((question) => question.status !== 'pending').length

  const run = async (action: () => Promise<SessionState | void>, after?: () => void) => {
    setBusy(true)
    setError(null)
    try {
      const result = await action()
      if (result) state.setData(result)
      after?.()
    } catch (caught) {
      setError(errorMessage(caught))
    } finally {
      setBusy(false)
    }
  }

  const submitSafety = () =>
    run(async () => {
      const result = await api<SafetyResult>(`/sessions/${sessionId}/safety`, {
        method: 'POST',
        body: { answers: safetyAnswers },
      })
      setSafetyResult(result)
      if (result.blocked) return undefined
      await api(`/sessions/${sessionId}/consent`, {
        method: 'POST',
        body: { transcript_consent: consent },
      })
      return api<SessionState>(`/sessions/${sessionId}`)
    })

  const updateConsent = (value: boolean) =>
    run(async () => {
      await api(`/sessions/${sessionId}/consent`, {
        method: 'POST',
        body: { transcript_consent: value },
      })
      return api<SessionState>(`/sessions/${sessionId}`)
    })

  const start = () => run(() => api<SessionState>(`/sessions/${sessionId}/start`, { method: 'POST' }))

  const submitAnswer = () => {
    if (!currentQuestion || !answerText.trim()) return
    void run(
      () =>
        api<SessionState>(`/sessions/${sessionId}/answers`, {
          method: 'POST',
          body: { question_id: currentQuestion.id, answer_text: answerText },
        }),
      () => setAnswerText(''),
    )
  }

  const skipQuestion = () => {
    if (!currentQuestion) return
    void run(() =>
      api<SessionState>(`/sessions/${sessionId}/questions/${currentQuestion.id}/skip`, {
        method: 'POST',
      }),
    )
  }

  const advance = () =>
    run(async () => {
      const result = await api<SessionState>(`/sessions/${sessionId}/advance`, { method: 'POST' })
      setComprehensionDone(false)
      setComprehensionText('')
      return result
    })

  const endEarly = () =>
    run(async () => {
      await api(`/sessions/${sessionId}/end-early`, { method: 'POST' })
      return api<SessionState>(`/sessions/${sessionId}`)
    })

  const submitComprehension = (skip = false) =>
    run(
      async () => {
        if (!skip && comprehensionText.trim() && data.last_answered_question_id) {
          await api(`/sessions/${sessionId}/comprehension`, {
            method: 'POST',
            body: {
              question_id: data.last_answered_question_id,
              understood: comprehensionText,
            },
          })
        }
        setComprehensionDone(true)
        return undefined
      },
      () => {
        setComprehensionText('')
      },
    )

  const header = (
    <div className="mb-6">
      <div className="mb-4 flex items-center justify-between">
        <Link
          to={`/rooms/${roomId}`}
          className="inline-flex items-center gap-1.5 text-sm font-medium text-ink-500 hover:text-ink-900"
        >
          <Icon name="arrow" className="h-4 w-4 rotate-180" /> Pause and leave
        </Link>
        <Badge tone={session.status === 'completed' ? 'mint' : 'neutral'}>
          {session.status === 'completed' ? 'Completed' : 'In progress'}
        </Badge>
      </div>
      <StageBar stage={session.stage} names={names} />
    </div>
  )

  if (session.stage === 'report' || (session.status === 'completed' && data.report)) {
    return (
      <div>
        {header}
        {data.report ? (
          <ReportView
            report={data.report}
            actions={
              <Link to={`/rooms/${roomId}`} className="btn-secondary text-xs">
                Back to room
              </Link>
            }
          />
        ) : (
          <div className="card p-8 text-center">
            <p className="text-sm text-ink-500">The report is being prepared.</p>
          </div>
        )}
      </div>
    )
  }

  if (session.status === 'cancelled') {
    return (
      <div>
        {header}
        <div className="card mx-auto max-w-lg p-8 text-center">
          <h2 className="text-2xl">Session ended</h2>
          <p className="mt-2 text-sm text-ink-500">
            Nothing was saved as a report because no answers were recorded. You can start again
            whenever you're ready.
          </p>
          <Link to={`/rooms/${roomId}`} className="btn-primary mt-6">
            Back to room
          </Link>
        </div>
      </div>
    )
  }

  if (session.stage === 'understanding') {
    const blocked = safetyResult?.blocked ?? data.safety.blocked
    const guidance = safetyResult?.guidance ?? data.safety.guidance
    const resources = safetyResult?.resources ?? data.safety.resources

    if (blocked) {
      return (
        <div>
          {header}
          <div className="card mx-auto max-w-2xl p-7">
            <span className="flex h-12 w-12 items-center justify-center rounded-2xl bg-amber-100 text-amber-700">
              <Icon name="shield" className="h-6 w-6" />
            </span>
            <h2 className="mt-4 text-2xl">Let's pause the joint session</h2>
            <p className="mt-2 text-sm leading-relaxed text-ink-600">
              What you described is not an ordinary disagreement, and a joint conversation is not the
              right format right now. Your partner will not be told why this session stopped.
            </p>
            <ul className="mt-5 space-y-2.5">
              {guidance.map((line) => (
                <li key={line} className="flex gap-2.5 text-sm leading-relaxed text-ink-700">
                  <Icon name="check" className="mt-0.5 h-4 w-4 shrink-0 text-mint-600" />
                  {line}
                </li>
              ))}
            </ul>
            <div className="mt-5 rounded-2xl bg-mint-50 p-4">
              <p className="text-xs font-semibold uppercase tracking-wide text-mint-800">
                Support outside Harmony
              </p>
              <ul className="mt-2 space-y-1.5 text-sm text-ink-600">
                {resources.map((resource) => (
                  <li key={resource}>{resource}</li>
                ))}
              </ul>
            </div>
            <button
              type="button"
              className="btn-secondary mt-6"
              onClick={() => navigate(`/rooms/${roomId}`)}
            >
              Leave this session
            </button>
          </div>
        </div>
      )
    }

    if (!data.safety.my_check_done) {
      const questions = safetyQuestions.data?.questions ?? []
      const complete = questions.every((question) => safetyAnswers[question.key] !== undefined)
      return (
        <div>
          {header}
          <div className="card mx-auto max-w-2xl p-7">
            <p className="text-xs font-semibold uppercase tracking-[0.16em] text-mint-600">
              Before you begin
            </p>
            <h2 className="mt-2 text-2xl">A quick check-in, just for you</h2>
            <p className="mt-2 text-sm leading-relaxed text-ink-500">
              Your partner will not see these answers. Safety matters more than finishing a session.
            </p>
            <div className="mt-6 space-y-4">
              {questions.map((question) => (
                <div key={question.key} className="rounded-2xl border border-mint-100 p-4">
                  <p className="text-sm font-medium text-ink-800">{question.text}</p>
                  <div className="mt-3 flex gap-2">
                    {[true, false].map((value) => (
                      <button
                        key={String(value)}
                        type="button"
                        onClick={() =>
                          setSafetyAnswers((current) => ({ ...current, [question.key]: value }))
                        }
                        className={`rounded-full border px-4 py-1.5 text-xs font-semibold transition ${
                          safetyAnswers[question.key] === value
                            ? 'border-mint-600 bg-mint-600 text-white'
                            : 'border-mint-200 bg-white text-ink-600 hover:border-mint-300'
                        }`}
                      >
                        {value ? 'Yes' : 'No'}
                      </button>
                    ))}
                  </div>
                </div>
              ))}
            </div>
            {safetyResult && safetyResult.risk_level === 'caution' && (
              <div className="mt-4 rounded-2xl bg-amber-50 p-4 text-sm text-amber-800">
                {guidance.map((line) => (
                  <p key={line}>{line}</p>
                ))}
              </div>
            )}
            <label className="mt-5 flex items-start gap-3 rounded-2xl bg-mint-50 p-4">
              <input
                type="checkbox"
                className="mt-1 h-4 w-4 accent-mint-600"
                checked={consent}
                onChange={(event) => setConsentChoice(event.target.checked)}
              />
              <span className="text-sm leading-relaxed text-ink-600">
                Keep our exact words in the joint report. Both of you must agree; otherwise the
                report paraphrases and stores no quotes.
              </span>
            </label>
            {error && <p className="mt-4 text-sm text-red-600">{error}</p>}
            <button
              type="button"
              className="btn-primary mt-6 w-full"
              onClick={submitSafety}
              disabled={busy || !complete}
            >
              {busy ? <Spinner /> : <Icon name="shield" className="h-4 w-4" />}
              Continue
            </button>
          </div>
        </div>
      )
    }

    if (!data.safety.partner_check_done && partner) {
      return (
        <div>
          {header}
          <Handoff
            name={partner.display_name}
            onContinue={() => {
              switchProfile(partner.id)
              setSafetyAnswers({})
              setSafetyResult(null)
            }}
          >
            Your check-in is done. {partner.display_name} needs to complete their own private check-in
            before the joint conversation can start.
          </Handoff>
        </div>
      )
    }

    return (
      <div>
        {header}
        <div className="card mx-auto max-w-lg p-8 text-center rise-in">
          <span className="mx-auto flex h-14 w-14 items-center justify-center rounded-2xl bg-mint-100 text-mint-700">
            <Icon name="check" className="h-7 w-7" strokeWidth={2.4} />
          </span>
          <h2 className="mt-4 text-2xl">You're both checked in</h2>
          <p className="mt-2 text-sm leading-relaxed text-ink-500">
            {names[0]} will speak first while {names[1]} listens. Questions appear one at a time.
            Either of you can skip a question, take a break, or stop.
          </p>
          <label className="mt-5 flex items-start gap-3 rounded-2xl bg-mint-50 p-4 text-left">
            <input
              type="checkbox"
              className="mt-1 h-4 w-4 accent-mint-600"
              checked={data.consent.mine}
              onChange={(event) => void updateConsent(event.target.checked)}
              disabled={busy}
            />
            <span className="text-sm leading-relaxed text-ink-600">
              Keep our exact words in the joint report.{' '}
              {data.consent.both
                ? 'You both agreed, so quotes will be included.'
                : data.consent.partner
                  ? 'Your partner agreed. The report paraphrases until you agree too.'
                  : 'The report paraphrases until you both agree.'}
            </span>
          </label>
          {error && <p className="mt-4 text-sm text-red-600">{error}</p>}
          <button type="button" className="btn-primary mt-6 w-full" onClick={start} disabled={busy}>
            {busy ? <Spinner /> : <Icon name="sparkles" className="h-4 w-4" />}
            Start the session
          </button>
          <p className="mt-4 text-xs text-ink-400">
            Hand the device to {names[0]} when you begin. Only the speaker sees the questions.
          </p>
        </div>
      </div>
    )
  }

  if (session.stage === 'analysis') {
    return (
      <div>
        {header}
        <div className="card mx-auto max-w-lg p-8 text-center">
          <span className="mx-auto flex h-14 w-14 items-center justify-center rounded-2xl bg-mint-100 text-mint-700">
            <Icon name="sparkles" className="h-6 w-6" />
          </span>
          <h2 className="mt-4 text-2xl">Bringing it together</h2>
          <p className="mt-2 text-sm leading-relaxed text-ink-500">
            Harmony will now prepare one joint report using only what was said in this session and
            what you both agreed to share. You will both receive the same report.
          </p>
          {error && <p className="mt-4 text-sm text-red-600">{error}</p>}
          <button type="button" className="btn-primary mt-6 w-full" onClick={advance} disabled={busy}>
            {busy ? <Spinner /> : <Icon name="book" className="h-4 w-4" />}
            Create the joint report
          </button>
        </div>
      </div>
    )
  }

  if (!data.is_my_turn) {
    if (!activeSpeaker) {
      return (
        <div>
          {header}
          <div className="card p-8 text-center">
            <p className="text-sm text-ink-500">This session has no active speaker.</p>
          </div>
        </div>
      )
    }
    return (
      <div>
        {header}
        <Handoff
          name={activeSpeaker.display_name}
          onContinue={() => switchProfile(activeSpeaker.id)}
        >
          It's {activeSpeaker.display_name}'s turn to speak. Hand over the device so only they see the
          questions. The other partner listens and can reflect back afterwards.
        </Handoff>
      </div>
    )
  }

  if (
    !comprehensionDone &&
    session.stage === 'partner_b' &&
    data.last_answered_question_id &&
    activeProfile?.id !== session.first_speaker_id
  ) {
    return (
      <div>
        {header}
        <div className="card mx-auto max-w-lg p-7">
          <p className="text-xs font-semibold uppercase tracking-[0.16em] text-mint-600">
            Optional
          </p>
          <h2 className="mt-2 text-2xl">What did you understand?</h2>
          <p className="mt-2 text-sm leading-relaxed text-ink-500">
            Before your turn, you can reflect back one thing you understood from{' '}
            {names[0]}. This is not a test, and you can skip it.
          </p>
          <textarea
            className="field mt-4 min-h-[110px] resize-y"
            placeholder="In one sentence, what I understood was…"
            value={comprehensionText}
            onChange={(event) => setComprehensionText(event.target.value)}
            maxLength={4000}
          />
          <div className="mt-4 flex gap-2">
            <button
              type="button"
              className="btn-primary"
              onClick={() => submitComprehension(false)}
              disabled={busy || !comprehensionText.trim()}
            >
              Save reflection
            </button>
            <button type="button" className="btn-ghost" onClick={() => submitComprehension(true)}>
              Skip
            </button>
          </div>
        </div>
      </div>
    )
  }

  if (!currentQuestion) {
    return (
      <div>
        {header}
        <div className="card mx-auto max-w-lg p-8 text-center">
          <span className="mx-auto flex h-14 w-14 items-center justify-center rounded-2xl bg-mint-100 text-mint-700">
            <Icon name="check" className="h-7 w-7" strokeWidth={2.4} />
          </span>
          <h2 className="mt-4 text-2xl">That's your turn, {activeProfile?.display_name}</h2>
          <p className="mt-2 text-sm leading-relaxed text-ink-500">
            Thank you for speaking. Pass the device on and continue when you're both ready.
          </p>
          {error && <p className="mt-4 text-sm text-red-600">{error}</p>}
          <button type="button" className="btn-primary mt-6 w-full" onClick={advance} disabled={busy}>
            {busy ? <Spinner /> : <Icon name="arrow" className="h-4 w-4" />}
            Continue
          </button>
        </div>
      </div>
    )
  }

  const total = questions.length
  const position = Math.min(answered + 1, total)

  return (
    <div>
      {header}
      <div className="mx-auto max-w-2xl">
        <div className="mb-4 flex items-center justify-between text-xs text-ink-400">
          <span>
            Question {position} of {total}
            {currentQuestion.kind === 'follow_up' && <Badge tone="blue"> follow-up</Badge>}
          </span>
          <span>{activeProfile?.display_name}, you're speaking</span>
        </div>
        <div className="h-1.5 overflow-hidden rounded-full bg-mint-100">
          <div
            className="h-full rounded-full bg-mint-500 transition-all"
            style={{ width: `${(answered / Math.max(total, 1)) * 100}%` }}
          />
        </div>

        <div className="card mt-5 p-7 rise-in" key={currentQuestion.id}>
          <p className="font-display text-xl leading-snug text-ink-900 sm:text-2xl">
            {currentQuestion.text}
          </p>
          <textarea
            className="field mt-5 min-h-[150px] resize-y"
            placeholder="Take your time. Write it in your own words."
            value={answerText}
            onChange={(event) => setAnswerText(event.target.value)}
            maxLength={8000}
          />
          {error && <p className="mt-3 text-sm text-red-600">{error}</p>}
          <div className="mt-4 flex flex-wrap items-center gap-2">
            <button
              type="button"
              className="btn-primary"
              onClick={submitAnswer}
              disabled={busy || !answerText.trim()}
            >
              {busy ? <Spinner /> : <Icon name="arrow" className="h-4 w-4" />}
              Next
            </button>
            <button type="button" className="btn-secondary" onClick={skipQuestion} disabled={busy}>
              Skip this question
            </button>
            <button
              type="button"
              className="btn-ghost ml-auto text-xs"
              onClick={() => setConfirmEnd(true)}
              disabled={busy}
            >
              Finish early
            </button>
          </div>
        </div>

        {confirmEnd && (
          <div className="card mt-4 p-5">
            <p className="text-sm font-medium">Finish now and create a partial report?</p>
            <p className="mt-1 text-xs text-ink-400">
              You can stop at any time. The report will note that the session ended early.
            </p>
            <div className="mt-3 flex gap-2">
              <button type="button" className="btn-secondary text-xs" onClick={endEarly} disabled={busy}>
                Yes, finish
              </button>
              <button type="button" className="btn-ghost text-xs" onClick={() => setConfirmEnd(false)}>
                Keep going
              </button>
            </div>
          </div>
        )}

        <Disclaimer className="mt-6" />
      </div>
    </div>
  )
}
