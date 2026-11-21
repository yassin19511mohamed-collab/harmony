import { useState } from 'react'
import { useApp } from '../context/AppContext'
import { errorMessage } from '../lib/api'
import { LANGUAGES } from '../lib/languages'
import type { Language } from '../lib/types'
import { Disclaimer, Icon, Spinner } from '../components/ui'

export function Setup() {
  const { bootstrap } = useApp()
  const [coupleName, setCoupleName] = useState('')
  const [nameA, setNameA] = useState('')
  const [nameB, setNameB] = useState('')
  const [langA, setLangA] = useState<Language>('en')
  const [langB, setLangB] = useState<Language>('en')
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState<string | null>(null)

  const submit = async (event: React.FormEvent) => {
    event.preventDefault()
    if (!nameA.trim() || !nameB.trim()) {
      setError('Please add both names.')
      return
    }
    if (nameA.trim().toLowerCase() === nameB.trim().toLowerCase()) {
      setError('Please use two different names so you can tell the profiles apart.')
      return
    }
    setBusy(true)
    setError(null)
    try {
      await bootstrap({
        couple_name: coupleName.trim() || `${nameA.trim()} & ${nameB.trim()}`,
        partner_a_name: nameA.trim(),
        partner_b_name: nameB.trim(),
        partner_a_language: langA,
        partner_b_language: langB,
      })
    } catch (caught) {
      setError(errorMessage(caught))
    } finally {
      setBusy(false)
    }
  }

  return (
    <div className="min-h-screen bg-sand lg:grid lg:grid-cols-[1.05fr_1fr]">
      <section className="relative hidden overflow-hidden bg-mint-700 px-14 py-16 text-white lg:flex lg:flex-col lg:justify-between">
        <div
          className="pointer-events-none absolute -right-24 top-10 h-80 w-80 rounded-full bg-mint-500/40 blur-3xl"
          aria-hidden="true"
        />
        <div
          className="pointer-events-none absolute -bottom-24 left-0 h-72 w-72 rounded-full bg-mint-300/30 blur-3xl"
          aria-hidden="true"
        />
        <div className="relative">
          <span className="flex h-11 w-11 items-center justify-center rounded-2xl bg-white/15">
            <Icon name="leaf" className="h-6 w-6" strokeWidth={1.6} />
          </span>
          <h1 className="mt-10 max-w-md font-display text-5xl leading-[1.08] text-white">
            A calmer way to understand each other.
          </h1>
          <p className="mt-6 max-w-md text-sm leading-relaxed text-mint-100">
            Harmony gives you and your partner a private space to talk things through, one topic at a
            time, and to leave with something practical to try.
          </p>
        </div>
        <div className="relative space-y-4">
          {[
            'Private topics stay private unless you share them.',
            'A neutral space — neither partner is put on trial.',
            'Safety comes first: harmful situations are not treated as ordinary disagreements.',
          ].map((line) => (
            <div key={line} className="flex items-start gap-3 text-sm text-mint-100">
              <span className="mt-0.5 flex h-5 w-5 shrink-0 items-center justify-center rounded-full bg-white/15">
                <Icon name="check" className="h-3 w-3" strokeWidth={2.4} />
              </span>
              {line}
            </div>
          ))}
          <p className="pt-4 text-xs text-mint-200/80">
            Harmony is not a therapist and does not diagnose or treat.
          </p>
        </div>
      </section>

      <section className="flex min-h-screen items-center justify-center px-5 py-12">
        <div className="w-full max-w-md rise-in">
          <div className="mb-8 flex items-center gap-2.5 lg:hidden">
            <span className="flex h-9 w-9 items-center justify-center rounded-xl bg-mint-600 text-white">
              <Icon name="leaf" className="h-5 w-5" />
            </span>
            <span className="font-display text-xl font-semibold">Harmony</span>
          </div>

          <p className="text-xs font-semibold uppercase tracking-[0.16em] text-mint-600">
            First-time setup
          </p>
          <h2 className="mt-2 text-3xl">Set up your shared space</h2>
          <p className="mt-2 text-sm leading-relaxed text-ink-500">
            This device will hold two separate profiles. You can each choose a language and decide
            later what to share.
          </p>

          <form onSubmit={submit} className="mt-8 space-y-5">
            <div>
              <label className="label" htmlFor="couple">
                What should we call your space?
              </label>
              <input
                id="couple"
                className="field"
                placeholder="e.g. Aya & Bassem"
                value={coupleName}
                onChange={(event) => setCoupleName(event.target.value)}
                maxLength={120}
              />
            </div>

            {[
              { id: 'a', label: 'First partner', name: nameA, setName: setNameA, lang: langA, setLang: setLangA },
              { id: 'b', label: 'Second partner', name: nameB, setName: setNameB, lang: langB, setLang: setLangB },
            ].map((field) => (
              <div key={field.id} className="rounded-2xl border border-mint-100 bg-white p-4">
                <p className="label">{field.label}</p>
                <div className="grid gap-2 sm:grid-cols-[1fr_auto]">
                  <input
                    className="field"
                    placeholder="Name"
                    value={field.name}
                    onChange={(event) => field.setName(event.target.value)}
                    maxLength={80}
                    required
                  />
                  <select
                    className="field sm:w-40"
                    value={field.lang}
                    onChange={(event) => field.setLang(event.target.value as Language)}
                    aria-label={`${field.label} language`}
                  >
                    {LANGUAGES.map((language) => (
                      <option key={language.value} value={language.value}>
                        {language.label}
                      </option>
                    ))}
                  </select>
                </div>
              </div>
            ))}

            {error && (
              <p className="flex items-start gap-2 rounded-2xl bg-red-50 px-4 py-3 text-sm text-red-700">
                <Icon name="alert" className="mt-0.5 h-4 w-4 shrink-0" />
                {error}
              </p>
            )}

            <button type="submit" className="btn-primary w-full" disabled={busy}>
              {busy ? <Spinner /> : <Icon name="arrow" className="h-4 w-4" />}
              Create our space
            </button>
            <Disclaimer />
          </form>
        </div>
      </section>
    </div>
  )
}
