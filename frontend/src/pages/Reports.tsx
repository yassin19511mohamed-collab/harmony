import { Link, useParams } from 'react-router-dom'
import { useApi, useDocumentTitle, useLoader } from '../lib/hooks'
import type { Report, Room } from '../lib/types'
import { EmptyState, Icon, PageHeader, ProgressBadge, Spinner } from '../components/ui'
import { ReportView } from '../components/ReportView'

export function Reports() {
  useDocumentTitle('Reports')
  const api = useApi()
  const reports = useLoader(() => api<{ reports: Report[] }>('/reports'), [api])
  const rooms = useLoader(() => api<{ rooms: Room[] }>('/rooms'), [api])

  const roomName = (roomId: number) =>
    rooms.data?.rooms.find((room) => room.id === roomId)?.title ?? 'Room'

  return (
    <div className="fade-in">
      <PageHeader
        eyebrow="History"
        title="Joint reports"
        description="Both partners receive the same report. Reports stay inside their room and are never ranked or scored."
      />

      {reports.loading ? (
        <div className="flex h-56 items-center justify-center text-mint-600">
          <Spinner className="h-7 w-7" />
        </div>
      ) : reports.data?.reports.length ? (
        <div className="grid gap-4 md:grid-cols-2">
          {reports.data.reports.map((report) => (
            <Link
              key={report.id}
              to={`/reports/${report.id}`}
              className="group flex flex-col rounded-3xl border border-mint-100 bg-white p-6 shadow-soft transition hover:-translate-y-0.5 hover:border-mint-300 hover:shadow-lift"
            >
              <div className="flex items-start justify-between gap-3">
                <div>
                  <p className="text-xs font-semibold uppercase tracking-[0.14em] text-mint-600">
                    {roomName(report.room_id)}
                  </p>
                  <h2 className="mt-1 text-xl">
                    {new Date(report.created_at).toLocaleDateString(undefined, {
                      year: 'numeric',
                      month: 'long',
                      day: 'numeric',
                    })}
                  </h2>
                </div>
                <ProgressBadge indicator={report.progress.indicator} />
              </div>
              <p className="mt-3 line-clamp-3 flex-1 text-sm leading-relaxed text-ink-600">
                {report.progress.summary}
              </p>
              <div className="mt-4 flex items-center justify-between border-t border-mint-50 pt-3 text-xs text-ink-400">
                <span>{report.session_overview.speakers?.join(' & ')}</span>
                <span className="inline-flex items-center gap-1 font-semibold text-mint-700">
                  Read <Icon name="arrow" className="h-3.5 w-3.5" />
                </span>
              </div>
            </Link>
          ))}
        </div>
      ) : (
        <EmptyState
          icon="book"
          title="No reports yet"
          description="Complete a session in any room and the joint report will appear here."
          action={
            <Link to="/rooms" className="btn-primary">
              Go to rooms
            </Link>
          }
        />
      )}
    </div>
  )
}

export function ReportDetail() {
  const { reportId } = useParams()
  const api = useApi()
  const report = useLoader(() => api<{ report: Report }>(`/reports/${reportId}`), [api, reportId])
  useDocumentTitle('Report')

  if (report.loading) {
    return (
      <div className="flex h-64 items-center justify-center text-mint-600">
        <Spinner className="h-7 w-7" />
      </div>
    )
  }
  if (!report.data) {
    return (
      <EmptyState
        icon="alert"
        title="Report not found"
        description={report.error ?? 'This report may have been deleted.'}
        action={
          <Link to="/reports" className="btn-secondary">
            All reports
          </Link>
        }
      />
    )
  }

  return (
    <div>
      <Link
        to="/reports"
        className="mb-5 inline-flex items-center gap-1.5 text-sm font-medium text-ink-500 hover:text-ink-900"
      >
        <Icon name="arrow" className="h-4 w-4 rotate-180" /> All reports
      </Link>
      <ReportView report={report.data.report} />
    </div>
  )
}
