import { useEffect, useMemo, useState } from 'react'
import { useApi, useDocumentTitle, useLoader } from '../lib/hooks'
import { errorMessage } from '../lib/api'
import type { OnboardingAnswer, OnboardingState, TopicGroup } from '../lib/types'
import { Badge, Icon, PageHeader, Spinner, Switch } from '../components/ui'

interface Selection {
  note: string
  share: boolean
}

export function Onboarding() {
  useDocumentTitle('Your topics')
  const api = useApi()
  const topics = useLoader(() => api<{ groups: TopicGroup[] }>('/onboarding/topics'), [api])
  const state = useLoader(() => api<OnboardingState>('/onboarding'), [api])
  const partner = useLoader(
    () => api<{ partner: { display_name: string }; answers: OnboardingAnswer[] }>('/onboarding/partner'),
    [api],
  )

  const [selection, setSelection] = useState<Record<string, Selection>>({})
  const [notSure, setNotSure] = useState(false)
  const [openGroup, setOpenGroup] = useState<string | null>(null)
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState<string | null>(null)
  const [saved, setSaved] = useState(false)

  useEffect(() => {
    if (!state.data) return
    const next: Record<string, Selection> = {}
    state.data.answers.forEach((answer) => {
      next[answer.topic_key] = { note: answer.note, share: answer.share_with_partner }
    })
    setSelection(next)
    setNotSure(state.data.not_sure)
  }, [state.data])

  const selectedCount = Object.keys(selection).length
  const sharedCount = Object.values(selection).filter((item) => item.share).length

  const labelFor = useMemo(() => {
    const map: Record<string, string> = {}
    topics.data?.groups.forEach((group) =>
      group.topics.forEach((topic) => {
        map[topic.key] = topic.label
      }),
    )
    return map
  }, [topics.data])

  const toggleTopic = (key: string) => {
    setSaved(false)
    setSelection((current) => {
      const next = { ...current }
      if (next[key]) delete next[key]
      else next[key] = { note: '', share: false }
      return next
    })
  }

  const updateSelection = (key: string, patch: Partial<Selection>) => {
    setSaved(false)
    setSelection((current) => ({ ...current, [key]: { ...current[key], ...patch } }))
  }

  const setAllSharing = (share: boolean) => {
    setSaved(false)
    setSelection((current) =>
      Object.fromEntries(
        Object.entries(current).map(([key, value]) => [key, { ...value, share }]),
      ),
    )
  }

  const save = async () => {
    if (selectedCount === 0 && !notSure) {
      setError("Choose at least one topic, or select 'I'm not sure yet'.")
      return
    }
    setBusy(true)
    setError(null)
    try {
      await api('/onboarding', {
        method: 'PUT',
        body: {
          answers: Object.entries(selection).map(([topic_key, value]) => ({
            topic_key,
            note: value.note,
            share_with_partner: value.share,
          })),
          not_sure: notSure,
          completed: true,
        },
      })
      await Promise.all([state.reload(), partner.reload()])
      setSaved(true)
    } catch (caught) {
      setError(errorMessage(caught))
    } finally {
      setBusy(false)
    }
  }

  if (topics.loading || state.loading) {
    return (
      <div className="flex h-64 items-center justify-center text-mint-600">
        <Spinner className="h-7 w-7" />
      </div>
    )
  }

  const sharedWithBoth = state.data?.shared_topics ?? []

  return (
    <div className="fade-in">
      <PageHeader
        eyebrow="Just for you"
        title="What would you like to work on?"
        description="Pick as many topics as you like and add a note if it helps. Nothing is shared with your partner unless you switch sharing on for that topic."
        action={
          <div className="flex items-center gap-2">
            {state.data?.completed && <Badge tone="mint">Completed</Badge>}
            <button type="button" className="btn-primary" onClick={save} disabled={busy}>
              {busy ? <Spinner /> : <Icon name="check" className="h-4 w-4" />}
              Save my choices
            </button>
          </div>
        }
      />

      <div className="mb-6 rounded-3xl border border-mint-200 bg-mint-50/70 p-5">
        <div className="flex items-start gap-3">
          <span className="mt-0.5 flex h-9 w-9 shrink-0 items-center justify-center rounded-xl bg-white text-mint-700 shadow-sm">
            <Icon name="lock" className="h-4 w-4" />
          </span>
          <div>
            <p className="text-sm font-semibold text-ink-900">Private by default</p>
            <p className="mt-1 max-w-3xl text-sm leading-relaxed text-ink-600">
              Harmony may use your private choices to prepare better questions, but it will never
              reveal a private topic or note to your partner — not in questions, summaries, reports or
              anywhere else. A topic only becomes shared when <em>both</em> of you choose to share it.
            </p>
          </div>
        </div>
      </div>

      <div className="grid gap-6 lg:grid-cols-[minmax(0,1.6fr)_minmax(0,1fr)]">
        <div className="space-y-4">
          {topics.data?.groups.map((group) => {
            const count = group.topics.filter((topic) => selection[topic.key]).length
            const open = openGroup === group.key || (openGroup === null && count > 0)
            return (
              <section key={group.key} className="card overflow-hidden">
                <button
                  type="button"
                  onClick={() => setOpenGroup(open && openGroup === group.key ? null : group.key)}
                  className="flex w-full items-center justify-between px-5 py-4 text-left"
                  aria-expanded={open}
                >
                  <span>
                    <span className="block text-base font-semibold">{group.title}</span>
                    <span className="block text-xs text-ink-400" dir="rtl">
                      {group.title_ar}
                    </span>
                  </span>
                  <span className="flex items-center gap-2">
                    {count > 0 && <Badge tone="mint">{count} selected</Badge>}
                    <Icon
                      name="chevron"
                      className={`h-4 w-4 text-ink-400 transition ${open ? 'rotate-90' : ''}`}
                    />
                  </span>
                </button>
                {open && (
                  <div className="border-t border-mint-50 px-5 py-4">
                    <div className="flex flex-wrap gap-2">
                      {group.topics.map((topic) => {
                        const active = Boolean(selection[topic.key])
                        return (
                          <button
                            key={topic.key}
                            type="button"
                            onClick={() => toggleTopic(topic.key)}
                            className={`inline-flex items-center gap-1.5 rounded-full border px-3 py-1.5 text-xs font-medium transition ${
                              active
                                ? 'border-mint-500 bg-mint-600 text-white'
                                : 'border-mint-200 bg-white text-ink-600 hover:border-mint-300 hover:bg-mint-50'
                            }`}
                          >
                            {active && <Icon name="check" className="h-3 w-3" strokeWidth={2.6} />}
                            {topic.label}
                          </button>
                        )
                      })}
                    </div>
                  </div>
                )}
              </section>
            )
          })}

          <button
            type="button"
            onClick={() => {
              setNotSure((value) => !value)
              setSaved(false)
            }}
            className={`flex w-full items-center gap-3 rounded-3xl border px-5 py-4 text-left transition ${
              notSure ? 'border-mint-400 bg-mint-50' : 'border-mint-100 bg-white hover:border-mint-200'
            }`}
          >
            <span
              className={`flex h-6 w-6 items-center justify-center rounded-full border ${
                notSure ? 'border-mint-600 bg-mint-600 text-white' : 'border-mint-200'
              }`}
            >
              {notSure && <Icon name="check" className="h-3.5 w-3.5" strokeWidth={2.6} />}
            </span>
            <span>
              <span className="block text-sm font-semibold">I'm not sure yet</span>
              <span className="block text-xs text-ink-400">
                That's okay. We can start with something gentle and figure it out together.
              </span>
            </span>
          </button>
        </div>

        <div className="space-y-4 lg:sticky lg:top-6 lg:self-start">
          <section className="card p-5">
            <div className="flex items-center justify-between">
              <h2 className="section-title">Your selections</h2>
              <Badge tone="neutral">{selectedCount}</Badge>
            </div>
            {selectedCount > 0 && (
              <div className="mt-3 flex flex-wrap gap-2">
                <button type="button" className="btn-secondary px-3 py-1.5 text-xs" onClick={() => setAllSharing(true)}>
                  Share all selected
                </button>
                <button type="button" className="btn-secondary px-3 py-1.5 text-xs" onClick={() => setAllSharing(false)}>
                  Keep all private
                </button>
              </div>
            )}
            <p className="mt-3 text-xs text-ink-400">
              {sharedCount} of {selectedCount} selected topic{selectedCount === 1 ? '' : 's'} shared
            </p>

            {selectedCount === 0 ? (
              <p className="mt-4 text-sm text-ink-400">
                Nothing selected yet. Choose a topic on the left to add a private note.
              </p>
            ) : (
              <ul className="mt-4 space-y-3">
                {Object.entries(selection).map(([key, value]) => (
                  <li key={key} className="rounded-2xl border border-mint-100 p-3.5">
                    <div className="flex items-start justify-between gap-3">
                      <p className="text-sm font-medium">{labelFor[key] ?? key}</p>
                      <button
                        type="button"
                        onClick={() => toggleTopic(key)}
                        className="text-ink-300 hover:text-red-500"
                        aria-label={`Remove ${labelFor[key] ?? key}`}
                      >
                        <Icon name="x" className="h-4 w-4" />
                      </button>
                    </div>
                    <textarea
                      className="field mt-2 min-h-[64px] resize-y text-xs"
                      placeholder="Optional: what would you like to say about this?"
                      value={value.note}
                      onChange={(event) => updateSelection(key, { note: event.target.value })}
                      maxLength={4000}
                    />
                    <div className="mt-2.5 flex items-center justify-between gap-3">
                      <span className="flex items-center gap-1.5 text-xs text-ink-500">
                        <Icon
                          name={value.share ? 'users' : 'lock'}
                          className="h-3.5 w-3.5 text-mint-600"
                        />
                        {value.share ? 'Shared with partner' : 'Private'}
                      </span>
                      <Switch
                        checked={value.share}
                        onChange={(share) => updateSelection(key, { share })}
                        label={`Share ${labelFor[key] ?? key} with partner`}
                      />
                    </div>
                  </li>
                ))}
              </ul>
            )}

            {error && <p className="mt-3 text-sm text-red-600">{error}</p>}
            {saved && (
              <p className="mt-3 flex items-center gap-1.5 text-sm font-medium text-mint-700">
                <Icon name="check" className="h-4 w-4" /> Saved
              </p>
            )}
            <button type="button" className="btn-primary mt-4 w-full" onClick={save} disabled={busy}>
              {busy ? <Spinner /> : <Icon name="check" className="h-4 w-4" />}
              Save my choices
            </button>
          </section>

          <section className="card p-5">
            <h2 className="section-title">Shared between you</h2>
            <p className="mt-1 text-xs text-ink-400">
              Topics you both chose to share. Private notes stay hidden.
            </p>
            {sharedWithBoth.length ? (
              <div className="mt-3 flex flex-wrap gap-1.5">
                {sharedWithBoth.map((key) => (
                  <span key={key} className="pill bg-mint-100 text-mint-700">
                    {labelFor[key] ?? key}
                  </span>
                ))}
              </div>
            ) : (
              <p className="mt-3 text-sm text-ink-400">No shared topics yet.</p>
            )}

            {partner.data && partner.data.answers.length > 0 && (
              <div className="mt-5 border-t border-mint-50 pt-4">
                <p className="text-xs font-semibold uppercase tracking-wide text-ink-400">
                  Shared by {partner.data.partner.display_name}
                </p>
                <ul className="mt-2 space-y-2">
                  {partner.data.answers.map((answer) => (
                    <li key={answer.topic_key} className="rounded-2xl bg-mint-50/60 px-3.5 py-2.5">
                      <p className="text-sm font-medium">{answer.label}</p>
                      {answer.note && (
                        <p className="mt-1 text-xs leading-relaxed text-ink-500">{answer.note}</p>
                      )}
                    </li>
                  ))}
                </ul>
              </div>
            )}
          </section>
        </div>
      </div>
    </div>
  )
}
