import { useState } from 'react'
import { Link, useNavigate, useParams } from 'react-router-dom'
import { useApi, useDocumentTitle, useLoader } from '../lib/hooks'
import { errorMessage } from '../lib/api'
import type { Agreement, RoomDetail as RoomDetailType } from '../lib/types'
import {
  Badge,
  Disclaimer,
  EmptyState,
  Icon,
  ProgressBadge,
  Spinner,
} from '../components/ui'

function ProgressTimeline({ progress }: { progress: RoomDetailType['progress'] }) {
  if (progress.length === 0) {
    return (
      <p className="text-sm text-ink-400">
        Progress appears after your first report in this room.
      </p>
    )
  }
  return (
    <ol className="relative space-y-4 border-l border-mint-200 pl-5">
      {progress.map((item) => (
        <li key={item.session_id} className="relative">
          <span className="absolute -left-[26px] top-1.5 h-2.5 w-2.5 rounded-full border-2 border-white bg-mint-500" />
          <div className="flex flex-wrap items-center gap-2">
            <ProgressBadge indicator={item.indicator} />
            <span className="text-xs text-ink-400">
              {new Date(item.created_at).toLocaleDateString(undefined, {
                year: 'numeric',
                month: 'short',
                day: 'numeric',
              })}
            </span>
          </div>
          <p className="mt-1.5 text-sm leading-relaxed text-ink-600">{item.summary}</p>
        </li>
      ))}
    </ol>
  )
}

export function RoomDetail() {
  const { roomId } = useParams()
  const api = useApi()
  const navigate = useNavigate()
  const detail = useLoader(
    () => api<RoomDetailType>(`/rooms/${roomId}`),
    [api, roomId],
  )
  const [starting, setStarting] = useState(false)
  const [error, setError] = useState<string | null>(null)
  const [agreementText, setAgreementText] = useState('')
  const [savingAgreement, setSavingAgreement] = useState(false)

  useDocumentTitle(detail.data?.room.title ?? 'Room')

  const startSession = async () => {
    if (!detail.data) return
    setStarting(true)
    setError(null)
    try {
      const state = await api<{ session: { id: number } }>('/sessions', {
        method: 'POST',
        body: { room_id: detail.data.room.id, transcript_consent: false },
      })
      navigate(`/rooms/${detail.data.room.id}/session/${state.session.id}`)
    } catch (caught) {
      setError(errorMessage(caught))
      setStarting(false)
    }
  }

  const addAgreement = async (event: React.FormEvent) => {
    event.preventDefault()
    if (!agreementText.trim() || !detail.data) return
    setSavingAgreement(true)
    try {
      await api<{ agreement: Agreement }>(`/rooms/${detail.data.room.id}/agreements`, {
        method: 'POST',
        body: { text: agreementText },
      })
      setAgreementText('')
      await detail.reload()
    } catch (caught) {
      setError(errorMessage(caught))
    } finally {
      setSavingAgreement(false)
    }
  }

  if (detail.loading) {
    return (
      <div className="flex h-64 items-center justify-center text-mint-600">
        <Spinner className="h-7 w-7" />
      </div>
    )
  }

  if (!detail.data) {
    return (
      <EmptyState
        icon="alert"
        title="Room not found"
        description={detail.error ?? 'This room may have been deleted.'}
        action={
          <Link to="/rooms" className="btn-secondary">
            Back to rooms
          </Link>
        }
      />
    )
  }

  const { room, sessions, reports, memories, agreements, progress } = detail.data
  const latestReport = reports[0]

  return (
    <div className="fade-in">
      <Link
        to="/rooms"
        className="mb-5 inline-flex items-center gap-1.5 text-sm font-medium text-ink-500 hover:text-ink-900"
      >
        <Icon name="arrow" className="h-4 w-4 rotate-180" /> All rooms
      </Link>

      <div className="card overflow-hidden">
        <div className="flex flex-col gap-5 p-6 sm:flex-row sm:items-start sm:justify-between sm:p-7">
          <div className="flex gap-4">
            <span className="flex h-14 w-14 shrink-0 items-center justify-center rounded-2xl bg-mint-100 text-mint-700">
              <Icon name={room.icon} className="h-6 w-6" />
            </span>
            <div>
              <div className="flex flex-wrap items-center gap-2">
                <h1 className="text-3xl">{room.title}</h1>
                {room.progress_indicator && <ProgressBadge indicator={room.progress_indicator} />}
              </div>
              <p className="mt-2 max-w-xl text-sm leading-relaxed text-ink-500">
                {room.description || 'No description yet.'}
              </p>
            </div>
          </div>
          <button type="button" className="btn-primary shrink-0" onClick={startSession} disabled={starting}>
            {starting ? <Spinner /> : <Icon name="sparkles" className="h-4 w-4" />}
            Start a session
          </button>
        </div>
        {error && <p className="border-t border-red-100 bg-red-50 px-6 py-3 text-sm text-red-700">{error}</p>}
      </div>

      <div className="mt-6 grid gap-6 lg:grid-cols-[minmax(0,1.5fr)_minmax(0,1fr)]">
        <div className="space-y-6">
          <section className="card p-6">
            <div className="mb-4 flex items-center justify-between">
              <h2 className="section-title">Reports</h2>
              {latestReport && <Badge tone="neutral">{reports.length} total</Badge>}
            </div>
            {reports.length ? (
              <ul className="space-y-2">
                {reports.map((report) => (
                  <li key={report.id}>
                    <Link
                      to={`/reports/${report.id}`}
                      className="flex items-center gap-3 rounded-2xl border border-mint-50 px-4 py-3 transition hover:border-mint-200 hover:bg-mint-50/50"
                    >
                      <span className="flex h-9 w-9 items-center justify-center rounded-xl bg-mint-100 text-mint-700">
                        <Icon name="book" className="h-4 w-4" />
                      </span>
                      <span className="min-w-0 flex-1">
                        <span className="block text-sm font-medium">
                          Session report ·{' '}
                          {new Date(report.created_at).toLocaleDateString(undefined, {
                            month: 'short',
                            day: 'numeric',
                            year: 'numeric',
                          })}
                        </span>
                        <span className="mt-0.5 block truncate text-xs text-ink-400">
                          {report.progress.summary}
                        </span>
                      </span>
                      <ProgressBadge indicator={report.progress.indicator} />
                    </Link>
                  </li>
                ))}
              </ul>
            ) : (
              <p className="text-sm text-ink-400">
                No reports in this room yet. Start a session to create the first one.
              </p>
            )}
          </section>

          <section className="card p-6">
            <h2 className="section-title">Agreements</h2>
            <p className="mt-1 text-xs text-ink-400">
              Both of you can add or close an agreement. Keep them small and specific.
            </p>
            <form onSubmit={addAgreement} className="mt-4 flex gap-2">
              <input
                className="field"
                placeholder="e.g. Phone-free dinner twice a week"
                value={agreementText}
                onChange={(event) => setAgreementText(event.target.value)}
                maxLength={2000}
              />
              <button type="submit" className="btn-secondary shrink-0" disabled={savingAgreement}>
                {savingAgreement ? <Spinner /> : <Icon name="plus" className="h-4 w-4" />}
                Add
              </button>
            </form>
            {agreements.length > 0 && (
              <ul className="mt-4 space-y-2">
                {agreements.map((agreement) => (
                  <li
                    key={agreement.id}
                    className="flex items-start gap-2.5 rounded-2xl bg-mint-50/60 px-4 py-3 text-sm text-ink-700"
                  >
                    <Icon name="check" className="mt-0.5 h-4 w-4 shrink-0 text-mint-600" />
                    <span className={agreement.status === 'done' ? 'line-through opacity-60' : ''}>
                      {agreement.text}
                    </span>
                  </li>
                ))}
              </ul>
            )}
          </section>

          <section className="card p-6">
            <h2 className="section-title">Session history</h2>
            {sessions.length ? (
              <ul className="mt-4 space-y-2">
                {sessions.map((session) => {
                  const summary = (
                    <div className="flex items-center gap-3">
                      <span className="flex h-8 w-8 items-center justify-center rounded-xl bg-mint-50 text-mint-700">
                        <Icon name="chat" className="h-4 w-4" />
                      </span>
                      <div>
                        <p className="text-sm font-medium">
                          {new Date(session.created_at).toLocaleDateString(undefined, {
                            month: 'short',
                            day: 'numeric',
                            year: 'numeric',
                          })}
                        </p>
                        <p className="text-xs text-ink-400">
                          {session.status === 'completed'
                            ? 'Completed'
                            : session.status === 'cancelled'
                              ? 'Cancelled'
                              : 'In progress'}
                          {session.ended_early ? ' · ended early' : ''}
                        </p>
                      </div>
                    </div>
                  )
                  if (session.status === 'active') {
                    return (
                      <li
                        key={session.id}
                        className="flex items-center justify-between rounded-2xl border border-mint-50 px-4 py-3"
                      >
                        {summary}
                        <Link
                          to={`/rooms/${room.id}/session/${session.id}`}
                          className="btn-secondary text-xs"
                        >
                          Resume
                        </Link>
                      </li>
                    )
                  }
                  return (
                    <li key={session.id}>
                      <Link
                        to={`/rooms/${room.id}/session/${session.id}/review`}
                        className="flex items-center justify-between rounded-2xl border border-mint-50 px-4 py-3 transition hover:border-mint-200 hover:bg-mint-50/40"
                      >
                        {summary}
                        <span className="flex items-center gap-2.5">
                          <Badge tone={session.status === 'completed' ? 'mint' : 'neutral'}>
                            {session.status}
                          </Badge>
                          <span className="inline-flex items-center gap-1 text-xs font-semibold text-mint-700">
                            Review
                            <Icon name="arrow" className="h-3.5 w-3.5" />
                          </span>
                        </span>
                      </Link>
                    </li>
                  )
                })}
              </ul>
            ) : (
              <p className="mt-4 text-sm text-ink-400">No sessions yet in this room.</p>
            )}
          </section>
        </div>

        <div className="space-y-6">
          <section className="card p-6">
            <h2 className="section-title">Progress timeline</h2>
            <p className="mb-4 mt-1 text-xs text-ink-400">
              Simple indicators — no scores, no ranking.
            </p>
            <ProgressTimeline progress={progress} />
          </section>

          <section className="card p-6">
            <div className="flex items-center justify-between">
              <h2 className="section-title">Saved memories</h2>
              <Link to="/memories" className="text-xs font-semibold text-mint-700">
                Manage
              </Link>
            </div>
            {memories.length ? (
              <ul className="mt-4 space-y-2.5">
                {memories.slice(0, 5).map((memory) => (
                  <li key={memory.id} className="rounded-2xl bg-mint-50/60 px-4 py-3">
                    <div className="mb-1 flex items-center gap-2">
                      <Badge tone={memory.scope === 'shared' ? 'mint' : 'neutral'}>
                        {memory.scope === 'shared' ? 'Shared' : 'Private'}
                      </Badge>
                      {memory.status === 'suggested' && <Badge tone="amber">Awaiting approval</Badge>}
                    </div>
                    <p className="text-sm leading-relaxed text-ink-700">{memory.content}</p>
                  </li>
                ))}
              </ul>
            ) : (
              <p className="mt-4 text-sm text-ink-400">Nothing saved for this room yet.</p>
            )}
          </section>

          <Disclaimer />
        </div>
      </div>
    </div>
  )
}
