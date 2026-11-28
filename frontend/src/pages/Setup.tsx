import { useState } from 'react'
import { Link, useNavigate } from 'react-router-dom'
import { useApp } from '../context/AppContext'
import { errorMessage } from '../lib/api'
import { LANGUAGES } from '../lib/languages'
import type { Language } from '../lib/types'
import { Disclaimer, Icon, Spinner } from '../components/ui'

const PROFILE_FIELDS = [
  { id: 'a', label: 'Your name' },
  { id: 'b', label: "Your partner's name" },
]

export function Setup({ mode = 'setup' }: { mode?: 'setup' | 'add' }) {
  const { bootstrap, createSpace } = useApp()
  const navigate = useNavigate()
  const adding = mode === 'add'
  const [names, setNames] = useState({ a: '', b: '' })
  const [languages, setLanguages] = useState<{ a: Language; b: Language }>({ a: 'en', b: 'en' })
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState<string | null>(null)

  const submit = async (event: React.FormEvent) => {
    event.preventDefault()
    const nameA = names.a.trim()
    const nameB = names.b.trim()
    if (!nameA || !nameB) {
      setError('Please add both names.')
      return
    }
    if (nameA.toLowerCase() === nameB.toLowerCase()) {
      setError('Please use two different names so you can tell the profiles apart.')
      return
    }
    setBusy(true)
    setError(null)
    try {
      const open = adding ? createSpace : bootstrap
      await open({
        couple_name: `${nameA} & ${nameB}`,
        partner_a_name: nameA,
        partner_b_name: nameB,
        partner_a_language: languages.a,
        partner_b_language: languages.b,
      })
      if (adding) navigate('/')
    } catch (caught) {
      setError(errorMessage(caught))
    } finally {
      setBusy(false)
    }
  }

  return (
    <div className="flex min-h-screen items-center justify-center bg-sand px-5 py-12">
      <div className="w-full max-w-md rise-in">
        <div className="mb-8 flex items-center gap-2.5">
          <span className="flex h-9 w-9 items-center justify-center rounded-xl bg-mint-600 text-white">
            <Icon name="leaf" className="h-5 w-5" />
          </span>
          <span className="font-display text-xl font-semibold">Harmony</span>
        </div>

        <h1 className="text-3xl">{adding ? 'Add new profiles' : 'Make your profiles'}</h1>
        <p className="mt-2 text-sm leading-relaxed text-ink-500">
          {adding
            ? 'A separate space for another couple sharing this device. The profiles already here keep their own rooms and reports.'
            : 'You name them. Each person gets their own profile, language and privacy settings on this device.'}
        </p>

        <form onSubmit={submit} className="mt-7 space-y-4">
          {PROFILE_FIELDS.map((field) => (
            <div key={field.id} className="card p-4">
              <label className="label" htmlFor={`name-${field.id}`}>
                {field.label}
              </label>
              <div className="grid gap-2 sm:grid-cols-[1fr_auto]">
                <input
                  id={`name-${field.id}`}
                  className="field"
                  placeholder="Name"
                  value={names[field.id as 'a' | 'b']}
                  onChange={(event) =>
                    setNames((current) => ({ ...current, [field.id]: event.target.value }))
                  }
                  maxLength={80}
                  required
                />
                <select
                  className="field sm:w-40"
                  value={languages[field.id as 'a' | 'b']}
                  onChange={(event) =>
                    setLanguages((current) => ({
                      ...current,
                      [field.id]: event.target.value as Language,
                    }))
                  }
                  aria-label={`${field.label} language`}
                >
                  {LANGUAGES.map((language) => (
                    <option key={language.value} value={language.value}>
                      {language.native} — {language.label}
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
            {adding ? 'Create profiles' : 'Continue'}
          </button>
          {adding && (
            <button
              type="button"
              className="btn-ghost w-full"
              onClick={() => navigate('/')}
              disabled={busy}
            >
              Cancel
            </button>
          )}
          <Disclaimer />
          {!adding && (
            <div className="rounded-2xl border border-mint-100 bg-white p-4 text-sm">
              <p className="font-medium">Two phones?</p>
              <p className="mt-1 text-xs leading-relaxed text-ink-500">
                Profiles here share one browser. With an account, each of you signs in from your
                own phone and still uses the same space.
              </p>
              <div className="mt-3 flex gap-2">
                <Link to="/signup" className="btn-secondary px-3 py-1.5 text-xs">
                  Create an account
                </Link>
                <Link to="/signin" className="btn-ghost px-3 py-1.5 text-xs">
                  Sign in
                </Link>
              </div>
            </div>
          )}
        </form>
      </div>
    </div>
  )
}
