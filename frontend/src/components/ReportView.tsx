import type { ReactNode } from 'react'
import type { Report } from '../lib/types'
import { Icon, ProgressBadge } from './ui'

function Section({
  icon,
  title,
  items,
  tone = 'plain',
  empty = 'Nothing noted.',
}: {
  icon: string
  title: string
  items: string[]
  tone?: 'plain' | 'mint' | 'amber'
  empty?: string
}) {
  const tones = {
    plain: 'border-mint-100 bg-white',
    mint: 'border-mint-200 bg-mint-50/60',
    amber: 'border-amber-200/70 bg-amber-50/50',
  }
  return (
    <section className={`rounded-3xl border p-5 ${tones[tone]}`}>
      <div className="mb-3 flex items-center gap-2.5">
        <span className="flex h-8 w-8 items-center justify-center rounded-xl bg-white text-mint-700 shadow-sm">
          <Icon name={icon} className="h-4 w-4" />
        </span>
        <h3 className="text-base font-semibold">{title}</h3>
      </div>
      {items.length === 0 ? (
        <p className="text-sm text-ink-400">{empty}</p>
      ) : (
        <ul className="space-y-2">
          {items.map((item, index) => (
            <li key={`${title}-${index}`} className="flex gap-2.5 text-sm leading-relaxed text-ink-700">
              <span className="mt-2 h-1.5 w-1.5 shrink-0 rounded-full bg-mint-400" />
              <span>{item}</span>
            </li>
          ))}
        </ul>
      )}
    </section>
  )
}

function Panel({ title, children, className = '' }: { title: string; children: ReactNode; className?: string }) {
  return (
    <div className={`rounded-3xl border border-mint-100 bg-white p-5 ${className}`}>
      <h3 className="mb-3 text-base font-semibold">{title}</h3>
      {children}
    </div>
  )
}

export function ReportView({ report, actions }: { report: Report; actions?: ReactNode }) {
  const date = new Date(report.created_at).toLocaleDateString(undefined, {
    year: 'numeric',
    month: 'short',
    day: 'numeric',
  })

  return (
    <div className="space-y-5 fade-in">
      <div className="card overflow-hidden">
        <div className="flex flex-wrap items-start justify-between gap-4 border-b border-mint-100 bg-mint-50/50 px-6 py-5">
          <div>
            <p className="text-xs font-semibold uppercase tracking-[0.16em] text-mint-600">
              Joint report
            </p>
            <h2 className="mt-1 text-2xl">{report.session_overview.room ?? 'Session report'}</h2>
            <p className="mt-1 text-xs text-ink-400">
              {date} · {report.session_overview.speakers?.join(' & ')} ·{' '}
              {report.session_overview.answers_recorded ?? 0} answers recorded
            </p>
          </div>
          <div className="flex flex-col items-end gap-2">
            <ProgressBadge indicator={report.progress.indicator} />
            {actions}
          </div>
        </div>
        <div className="grid gap-4 px-6 py-5 sm:grid-cols-2">
          <div>
            <p className="label">Progress</p>
            <p className="text-sm leading-relaxed text-ink-700">{report.progress.summary}</p>
          </div>
          <div>
            <p className="label">Shared topics</p>
            {report.session_overview.shared_topics?.length ? (
              <div className="flex flex-wrap gap-1.5">
                {report.session_overview.shared_topics.map((topic) => (
                  <span key={topic} className="pill bg-mint-100 text-mint-700">
                    {topic}
                  </span>
                ))}
              </div>
            ) : (
              <p className="text-sm text-ink-400">No shared topics were identified.</p>
            )}
          </div>
        </div>
      </div>

      <Section icon="heart" title="Positive aspects" items={report.positive_aspects} tone="mint" />

      <div className="grid gap-4 md:grid-cols-2">
        {report.perspectives.map((perspective) => (
          <Panel key={perspective.name} title={`${perspective.name}'s perspective`}>
            <p className="text-sm leading-relaxed text-ink-700">{perspective.summary}</p>
            {perspective.highlights?.length > 0 && (
              <ul className="mt-3 space-y-2 border-t border-mint-100 pt-3">
                {perspective.highlights.map((highlight, index) => (
                  <li key={index} className="text-sm italic leading-relaxed text-ink-500">
                    “{highlight}”
                  </li>
                ))}
              </ul>
            )}
          </Panel>
        ))}
      </div>

      <div className="grid gap-4 md:grid-cols-2">
        <Section icon="users" title="Shared concerns" items={report.shared_concerns} />
        <Section
          icon="alert"
          title="Possible misunderstandings"
          items={report.possible_misunderstandings}
          tone="amber"
        />
      </div>

      <Section icon="sparkles" title="Areas that may need improvement" items={report.areas_to_improve} />

      <div className="grid gap-4 md:grid-cols-2">
        <Section icon="arrow" title="Practical suggestions" items={report.practical_suggestions} />
        <Section icon="check" title="Agreements and next steps" items={report.agreements_next_steps} tone="mint" />
      </div>

      <Section icon="leaf" title="Suggested activities" items={report.suggested_activities} tone="mint" />

      <div className="grid gap-4 md:grid-cols-2">
        <Panel title="What was actually said">
          {report.disclosures.facts.length === 0 ? (
            <p className="text-sm text-ink-400">No direct statements were recorded.</p>
          ) : (
            <ul className="space-y-2">
              {report.disclosures.facts.map((fact, index) => (
                <li key={index} className="border-l-2 border-mint-300 pl-3 text-sm leading-relaxed text-ink-700">
                  {fact}
                </li>
              ))}
            </ul>
          )}
        </Panel>
        <Panel title="AI observations (not facts)">
          <ul className="space-y-2">
            {report.disclosures.interpretations.map((note, index) => (
              <li key={index} className="text-sm leading-relaxed text-ink-500">
                {note}
              </li>
            ))}
          </ul>
        </Panel>
      </div>

      {report.uncertainty_notes.length > 0 && (
        <div className="rounded-3xl border border-dashed border-mint-200 bg-white/60 p-5">
          <div className="mb-2 flex items-center gap-2 text-sm font-semibold text-ink-700">
            <Icon name="clock" className="h-4 w-4 text-ink-400" />
            Where this report is uncertain
          </div>
          <ul className="space-y-1.5">
            {report.uncertainty_notes.map((note, index) => (
              <li key={index} className="text-xs leading-relaxed text-ink-500">
                {note}
              </li>
            ))}
          </ul>
        </div>
      )}

      <p className="text-center text-[11px] text-ink-400">
        Generated by {report.generated_by}. Harmony is not a therapist and this report is not a
        diagnosis.
      </p>
    </div>
  )
}
