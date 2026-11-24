import { Link, useParams } from 'react-router-dom'
import { useApi, useDocumentTitle, useLoader } from '../lib/hooks'
import type { SessionReview, SessionReviewQuestion, SessionReviewSpeaker } from '../lib/types'
import { Badge, Disclaimer, Icon, Spinner } from '../components/ui'

function formatDate(value: string | null): string {
  if (!value) return ''
  return new Date(value).toLocaleDateString(undefined, {
    year: 'numeric',
    month: 'short',
    day: 'numeric',
  })
}

function QuestionCard({ question }: { question: SessionReviewQuestion }) {
  return (
    <li className="rounded-2xl border border-mint-100 bg-white px-4 py-3.5">
      <div className="flex flex-wrap items-center gap-2">
        <p className="text-sm font-medium leading-relaxed text-ink-800">{question.text}</p>
        {question.kind === 'follow_up' && <Badge tone="blue">follow-up</Badge>}
        {question.status === 'skipped' && <Badge tone="neutral">skipped</Badge>}
        {question.status === 'pending' && <Badge tone="amber">not answered</Badge>}
      </div>
      {question.answer_text ? (
        <p className="mt-2 whitespace-pre-line rounded-xl bg-mint-50/70 px-3.5 py-2.5 text-sm leading-relaxed text-ink-700">
          {question.answer_text}
        </p>
      ) : question.answer_withheld ? (
        <p className="mt-2 flex items-start gap-2 text-xs leading-relaxed text-ink-400">
          <Icon name="lock" className="mt-0.5 h-3.5 w-3.5 shrink-0" />
          Answered. The exact wording stays hidden because you did not both agree to keep the
          conversation word for word.
        </p>
      ) : question.status === 'skipped' ? (
        <p className="mt-2 text-xs text-ink-400">Skipped — no answer was recorded.</p>
      ) : (
        <p className="mt-2 text-xs text-ink-400">No answer was recorded for this question.</p>
      )}
      {question.reflections.map((reflection) => (
        <p
          key={`${question.id}-${reflection.profile_id}`}
          className="mt-2 rounded-xl bg-mint-50/40 px-3.5 py-2.5 text-xs leading-relaxed text-ink-500"
        >
          <span className="font-semibold text-ink-600">
            {reflection.is_me ? 'You reflected back' : `${reflection.name} reflected back`}:
          </span>{' '}
          {reflection.text ?? 'wording hidden — you did not both agree to keep exact words.'}
        </p>
      ))}
    </li>
  )
}

function SpeakerSection({ speaker }: { speaker: SessionReviewSpeaker }) {
  return (
    <section className="card p-6">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <h2 className="section-title">
          {speaker.is_me ? `${speaker.name} (you)` : speaker.name}
        </h2>
        <p className="text-xs text-ink-400">
          {speaker.answered} answered · {speaker.skipped} skipped
        </p>
      </div>
      {speaker.questions.length ? (
        <ul className="mt-4 space-y-2.5">
          {speaker.questions.map((question) => (
            <QuestionCard key={question.id} question={question} />
          ))}
        </ul>
      ) : (
        <p className="mt-3 text-sm text-ink-400">
          No questions were saved for this partner in this session.
        </p>
      )}
    </section>
  )
}

export function SessionReviewPage() {
  const { roomId, sessionId } = useParams()
  const api = useApi()
  const state = useLoader(
    () => api<SessionReview>(`/rooms/${roomId}/sessions/${sessionId}/review`),
    [api, roomId, sessionId],
  )

  useDocumentTitle('Session review')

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
        <p className="text-sm text-ink-500">
          {state.error ?? 'This session could not be opened.'}
        </p>
        <Link to={`/rooms/${roomId}`} className="btn-secondary mt-4">
          Back to room
        </Link>
      </div>
    )
  }

  const { session, room, speakers, consent, report_id: reportId } = state.data
  const hasQuestions = speakers.some((speaker) => speaker.questions.length > 0)

  return (
    <div>
      <div className="mb-6">
        <div className="mb-4 flex flex-wrap items-center justify-between gap-2">
          <Link
            to={`/rooms/${room.id}`}
            className="inline-flex items-center gap-1.5 text-sm font-medium text-ink-500 hover:text-ink-900"
          >
            <Icon name="arrow" className="h-4 w-4 rotate-180" /> Back to {room.title}
          </Link>
          <div className="flex items-center gap-2">
            <Badge tone="neutral">
              <Icon name="lock" className="mr-1 inline h-3 w-3" />
              Read only
            </Badge>
            <Badge tone={session.status === 'completed' ? 'mint' : 'neutral'}>
              {session.status === 'completed' ? 'Completed' : 'Cancelled'}
            </Badge>
          </div>
        </div>
        <h1 className="text-3xl sm:text-4xl">Session review</h1>
        <p className="mt-2 text-sm text-ink-500">
          {formatDate(session.completed_at ?? session.started_at)}
          {session.ended_early ? ' · ended early' : ''}
          {session.completed_at ? '' : ' · no report was created'}
        </p>
      </div>

      <div className="grid gap-6 lg:grid-cols-[minmax(0,1fr)_minmax(0,320px)]">
        <div className="space-y-6">
          {hasQuestions ? (
            speakers.map((speaker) => (
              <SpeakerSection key={speaker.profile_id} speaker={speaker} />
            ))
          ) : (
            <section className="card p-6">
              <h2 className="section-title">No conversation was saved</h2>
              <p className="mt-2 text-sm leading-relaxed text-ink-500">
                This session ended before any questions were answered, so there is nothing to
                review here. You can start a new session in this room whenever you are both ready.
              </p>
            </section>
          )}
        </div>

        <div className="space-y-6">
          <section className="card p-6">
            <h2 className="section-title">Joint report</h2>
            {reportId ? (
              <>
                <p className="mt-2 text-sm leading-relaxed text-ink-500">
                  The report both partners received after this session.
                </p>
                <Link to={`/reports/${reportId}`} className="btn-secondary mt-4 w-full">
                  <Icon name="book" className="h-4 w-4" />
                  Read the report
                </Link>
              </>
            ) : (
              <p className="mt-2 text-sm leading-relaxed text-ink-500">
                No report was created for this session.
              </p>
            )}
          </section>

          <section className="card p-6">
            <h2 className="section-title">What is shown here</h2>
            <ul className="mt-3 space-y-2 text-xs leading-relaxed text-ink-500">
              <li className="flex gap-2">
                <Icon name="check" className="mt-0.5 h-3.5 w-3.5 shrink-0 text-mint-600" />
                Your own answers are always yours to read.
              </li>
              <li className="flex gap-2">
                <Icon
                  name={consent.both ? 'check' : 'lock'}
                  className="mt-0.5 h-3.5 w-3.5 shrink-0 text-mint-600"
                />
                {consent.both
                  ? 'You both agreed to keep exact words, so your partner’s answers are shown too.'
                  : 'Your partner’s exact words stay hidden because you did not both agree to keep the conversation word for word.'}
              </li>
              <li className="flex gap-2">
                <Icon name="shield" className="mt-0.5 h-3.5 w-3.5 shrink-0 text-mint-600" />
                A finished session cannot be edited, reopened or restarted from here.
              </li>
            </ul>
          </section>

          <Link to={`/rooms/${room.id}`} className="btn-secondary w-full">
            Back to room
          </Link>
        </div>
      </div>

      <Disclaimer className="mt-8" />
    </div>
  )
}
