import { Link } from 'react-router-dom'
import { useApp } from '../context/AppContext'
import { useApi, useDocumentTitle, useLoader } from '../lib/hooks'
import type { ActivityItem, Overview, Profile } from '../lib/types'
import {
  Badge,
  Disclaimer,
  EmptyState,
  Icon,
  PageHeader,
  ProgressBadge,
  Spinner,
} from '../components/ui'

function greeting() {
  const hour = new Date().getHours()
  if (hour < 12) return 'Good morning'
  if (hour < 18) return 'Good afternoon'
  return 'Good evening'
}

const ACTIVITY_META: Record<ActivityItem['kind'], { icon: string; label: string }> = {
  session: { icon: 'chat', label: 'Session' },
  report: { icon: 'book', label: 'Report' },
  memory: { icon: 'leaf', label: 'Memory' },
  agreement: { icon: 'check', label: 'Agreement' },
}

function RoomCard({ room }: { room: Overview['rooms'][number] }) {
  return (
    <Link
      to={`/rooms/${room.id}`}
      className="group flex flex-col rounded-3xl border border-mint-100 bg-white p-5 shadow-soft transition hover:-translate-y-0.5 hover:border-mint-300 hover:shadow-lift"
    >
      <div className="flex items-start justify-between">
        <span className="flex h-11 w-11 items-center justify-center rounded-2xl bg-mint-100 text-mint-700">
          <Icon name={room.icon} className="h-5 w-5" />
        </span>
        {room.progress_indicator && <ProgressBadge indicator={room.progress_indicator} />}
      </div>
      <h3 className="mt-4 text-base font-semibold">{room.title}</h3>
      <p className="mt-1 line-clamp-2 flex-1 text-sm leading-relaxed text-ink-500">{room.description}</p>
      <div className="mt-4 flex items-center justify-between border-t border-mint-50 pt-3 text-xs text-ink-400">
        <span>{room.session_count ?? 0} session{room.session_count === 1 ? '' : 's'}</span>
        <span className="inline-flex items-center gap-1 font-semibold text-mint-700">
          Open <Icon name="arrow" className="h-3.5 w-3.5" />
        </span>
      </div>
    </Link>
  )
}

export function Dashboard() {
  useDocumentTitle('Dashboard')
  const api = useApi()
  const { activeProfile, partner, couple } = useApp()
  const overview = useLoader(() => api<Overview>('/overview'), [api])
  const activity = useLoader(() => api<{ activity: ActivityItem[] }>('/activity?limit=8'), [api])
  const me = useLoader(
    () => api<{ profile: Profile; partner: Profile | null; onboarding_completed: boolean }>('/me'),
    [api],
  )

  if (overview.loading || !activeProfile) {
    return (
      <div className="flex h-64 items-center justify-center text-mint-600">
        <Spinner className="h-7 w-7" />
      </div>
    )
  }

  const data = overview.data
  const latestReport = data?.recent_reports[0]
  const onboardingDone = me.data?.onboarding_completed

  return (
    <div className="fade-in">
      <PageHeader
        eyebrow={couple?.name}
        title={`${greeting()}, ${activeProfile.display_name}`}
        description={
          partner
            ? `You're sharing this space with ${partner.display_name}. Start with one room, or pick up where you left off.`
            : undefined
        }
      />

      <div className="grid gap-5 lg:grid-cols-[1.5fr_1fr]">
        <section className="relative overflow-hidden rounded-4xl bg-mint-700 p-7 text-white shadow-lift sm:p-9">
          <div className="pointer-events-none absolute -right-16 -top-16 h-56 w-56 rounded-full bg-mint-500/40 blur-2xl" />
          <div className="pointer-events-none absolute -bottom-20 right-24 h-40 w-40 rounded-full bg-mint-300/30 blur-2xl" />
          <div className="relative">
            <p className="text-xs font-semibold uppercase tracking-[0.16em] text-mint-200">
              Ready when you are
            </p>
            <h2 className="mt-3 max-w-md font-display text-3xl leading-tight text-white">
              A short, structured conversation — with a report you both keep.
            </h2>
            <p className="mt-3 max-w-md text-sm leading-relaxed text-mint-100">
              Four stages: understand the situation, each of you speaks while the other listens, then
              you get a joint report with practical next steps.
            </p>
            <div className="mt-6 flex flex-wrap gap-3">
              <Link to="/rooms" className="btn bg-white text-mint-800 hover:bg-mint-50">
                Start a session <Icon name="arrow" className="h-4 w-4" />
              </Link>
              {!onboardingDone && (
                <Link
                  to="/onboarding"
                  className="btn border border-white/25 text-white hover:bg-white/10"
                >
                  Choose your topics
                </Link>
              )}
            </div>
            <div className="mt-7 flex flex-wrap items-center gap-x-6 gap-y-2 text-xs text-mint-200">
              <span className="inline-flex items-center gap-1.5">
                <Icon name="lock" className="h-3.5 w-3.5" /> Private by default
              </span>
              <span className="inline-flex items-center gap-1.5">
                <Icon name="users" className="h-3.5 w-3.5" /> Neutral for both of you
              </span>
              <span className="inline-flex items-center gap-1.5">
                <Icon name="shield" className="h-3.5 w-3.5" /> Safety checked first
              </span>
            </div>
          </div>
        </section>

        <section className="card p-6">
          <div className="flex items-center justify-between">
            <h2 className="section-title">Latest report</h2>
            {latestReport && <ProgressBadge indicator={latestReport.progress.indicator} />}
          </div>
          {latestReport ? (
            <>
              <p className="mt-1 text-xs text-ink-400">
                {latestReport.session_overview.room} ·{' '}
                {new Date(latestReport.created_at).toLocaleDateString()}
              </p>
              <p className="mt-3 text-sm leading-relaxed text-ink-700">
                {latestReport.progress.summary}
              </p>
              <ul className="mt-4 space-y-2">
                {latestReport.positive_aspects.slice(0, 2).map((item, index) => (
                  <li key={index} className="flex gap-2 text-sm text-ink-600">
                    <Icon name="check" className="mt-0.5 h-4 w-4 shrink-0 text-mint-600" />
                    {item}
                  </li>
                ))}
              </ul>
              <Link
                to={`/reports/${latestReport.id}`}
                className="mt-5 inline-flex items-center gap-1.5 text-sm font-semibold text-mint-700 hover:text-mint-800"
              >
                Read the full report <Icon name="arrow" className="h-4 w-4" />
              </Link>
            </>
          ) : (
            <div className="mt-4">
              <p className="text-sm text-ink-500">
                No reports yet. Your first joint report will appear here after a session.
              </p>
            </div>
          )}
        </section>
      </div>

      <div className="mt-9 flex items-center justify-between">
        <h2 className="section-title">Your rooms</h2>
        <Link to="/rooms" className="text-sm font-semibold text-mint-700 hover:text-mint-800">
          Manage rooms
        </Link>
      </div>
      <div className="mt-4 grid gap-4 sm:grid-cols-2 xl:grid-cols-3">
        {data?.rooms.map((room) => <RoomCard key={room.id} room={room} />)}
      </div>

      <div className="mt-9 grid gap-5 lg:grid-cols-[1.4fr_1fr]">
        <section className="card p-6">
          <h2 className="section-title">Recent activity</h2>
          {activity.data?.activity.length ? (
            <ul className="mt-4 space-y-1">
              {activity.data.activity.map((item) => {
                const meta = ACTIVITY_META[item.kind]
                const href =
                  item.kind === 'report'
                    ? `/reports/${item.id}`
                    : item.kind === 'memory'
                      ? '/memories'
                      : item.room_id
                        ? `/rooms/${item.room_id}`
                        : '/'
                return (
                  <li key={`${item.kind}-${item.id}`}>
                    <Link
                      to={href}
                      className="flex items-start gap-3 rounded-2xl px-3 py-2.5 transition hover:bg-mint-50"
                    >
                      <span className="mt-0.5 flex h-8 w-8 shrink-0 items-center justify-center rounded-xl bg-mint-100 text-mint-700">
                        <Icon name={meta.icon} className="h-4 w-4" />
                      </span>
                      <span className="min-w-0 flex-1">
                        <span className="flex flex-wrap items-center gap-2">
                          <span className="text-sm font-medium">{meta.label}</span>
                          {item.room_title && <Badge tone="neutral">{item.room_title}</Badge>}
                          {item.indicator && <ProgressBadge indicator={item.indicator} />}
                        </span>
                        <span className="mt-0.5 block truncate text-xs text-ink-400">
                          {item.summary || item.preview || item.status || ''}
                        </span>
                      </span>
                      <span className="shrink-0 text-[11px] text-ink-300">
                        {new Date(item.at).toLocaleDateString(undefined, {
                          month: 'short',
                          day: 'numeric',
                        })}
                      </span>
                    </Link>
                  </li>
                )
              })}
            </ul>
          ) : (
            <div className="mt-4">
              <EmptyState
                icon="clock"
                title="Nothing here yet"
                description="Sessions, reports and saved memories will show up here."
              />
            </div>
          )}
        </section>

        <section className="card p-6">
          <h2 className="section-title">Agreements</h2>
          <p className="mt-1 text-xs text-ink-400">Small commitments you both keep.</p>
          {data?.agreements.length ? (
            <ul className="mt-4 space-y-3">
              {data.agreements.map((agreement) => (
                <li key={agreement.id} className="flex gap-2.5 text-sm leading-relaxed text-ink-700">
                  <span className="mt-0.5 flex h-5 w-5 shrink-0 items-center justify-center rounded-full bg-mint-100 text-mint-700">
                    <Icon name="check" className="h-3 w-3" strokeWidth={2.4} />
                  </span>
                  {agreement.text}
                </li>
              ))}
            </ul>
          ) : (
            <p className="mt-4 text-sm text-ink-400">
              No agreements saved yet. Add them inside a room after a session.
            </p>
          )}
          <div className="mt-6 rounded-2xl bg-mint-50 p-4">
            <p className="text-xs font-semibold text-mint-800">A gentle reminder</p>
            <p className="mt-1 text-xs leading-relaxed text-ink-500">
              One small, specific change is usually more useful than a long list of promises.
            </p>
          </div>
        </section>
      </div>

      <Disclaimer className="mt-10" />
    </div>
  )
}
