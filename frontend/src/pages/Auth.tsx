import { useEffect, useState } from 'react'
import { Link, useLocation, useNavigate, useSearchParams } from 'react-router-dom'
import { useApp } from '../context/AppContext'
import { api, errorMessage } from '../lib/api'
import { LANGUAGES } from '../lib/languages'
import type { InvitePreview, Language } from '../lib/types'
import { Disclaimer, Icon, Spinner } from '../components/ui'

function Frame({ children }: { children: React.ReactNode }) {
  return (
    <div className="flex min-h-screen items-center justify-center bg-sand px-5 py-12">
      <div className="w-full max-w-md rise-in">
        <Link to="/" className="mb-8 flex items-center gap-2.5">
          <span className="flex h-9 w-9 items-center justify-center rounded-xl bg-mint-600 text-white">
            <Icon name="leaf" className="h-5 w-5" />
          </span>
          <span className="font-display text-xl font-semibold">Harmony</span>
        </Link>
        {children}
        <Disclaimer className="mt-8" />
      </div>
    </div>
  )
}

function LanguagePicker({
  value,
  onChange,
  id,
}: {
  value: Language
  onChange: (value: Language) => void
  id: string
}) {
  return (
    <select
      id={id}
      className="field"
      value={value}
      onChange={(event) => onChange(event.target.value)}
    >
      {LANGUAGES.filter((item) => ['en', 'ar', 'ar-EG', 'ar-SA'].includes(item.value)).map((item) => (
        <option key={item.value} value={item.value}>
          {item.native === item.label ? item.label : `${item.native} — ${item.label}`}
        </option>
      ))}
    </select>
  )
}

export function SignIn() {
  const { signIn, acceptInvite } = useApp()
  const navigate = useNavigate()
  const [params] = useSearchParams()
  const invite = params.get('invite')
  const [email, setEmail] = useState('')
  const [password, setPassword] = useState('')
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState<string | null>(null)

  const submit = async (event: React.FormEvent) => {
    event.preventDefault()
    setBusy(true)
    setError(null)
    try {
      await signIn(email.trim(), password)
      if (invite) {
        try {
          await acceptInvite(invite)
        } catch (caught) {
          // Signing in still worked; only joining the invitation failed.
          setError(errorMessage(caught))
          setBusy(false)
          return
        }
      }
      navigate('/')
    } catch (caught) {
      setError(errorMessage(caught))
      setBusy(false)
    }
  }

  return (
    <Frame>
      <h1 className="text-3xl">Welcome back</h1>
      <p className="mt-2 text-sm leading-relaxed text-ink-500">
        Sign in on any phone or computer. Your partner keeps their own sign-in and their own
        private notes.
      </p>

      <form onSubmit={submit} className="mt-7 space-y-4">
        <div>
          <label className="label" htmlFor="signin-email">
            Email
          </label>
          <input
            id="signin-email"
            className="field"
            type="email"
            autoComplete="email"
            value={email}
            onChange={(event) => setEmail(event.target.value)}
            required
          />
        </div>
        <div>
          <label className="label" htmlFor="signin-password">
            Password
          </label>
          <input
            id="signin-password"
            className="field"
            type="password"
            autoComplete="current-password"
            value={password}
            onChange={(event) => setPassword(event.target.value)}
            required
          />
        </div>
        {error && <p className="text-sm text-red-600">{error}</p>}
        <button type="submit" className="btn-primary w-full" disabled={busy}>
          {busy ? <Spinner /> : <Icon name="arrow" className="h-4 w-4" />}
          Sign in
        </button>
      </form>

      <p className="mt-5 text-sm text-ink-500">
        No account yet?{' '}
        <Link
          to={invite ? `/invite/${invite}` : '/signup'}
          className="font-semibold text-mint-700 hover:text-mint-800"
        >
          Create one
        </Link>
      </p>
      <p className="mt-3 text-xs leading-relaxed text-ink-400">
        We cannot email you a reset link yet. Choose a password you will remember, or keep a
        written copy somewhere safe.
      </p>
    </Frame>
  )
}

export function SignUp() {
  const { signUp } = useApp()
  const navigate = useNavigate()
  const [name, setName] = useState('')
  const [email, setEmail] = useState('')
  const [password, setPassword] = useState('')
  const [spaceName, setSpaceName] = useState('')
  const [language, setLanguage] = useState<Language>('en')
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState<string | null>(null)

  const submit = async (event: React.FormEvent) => {
    event.preventDefault()
    setBusy(true)
    setError(null)
    try {
      await signUp({
        email: email.trim(),
        password,
        display_name: name.trim(),
        language,
        couple_name: spaceName.trim() || undefined,
      })
      navigate('/')
    } catch (caught) {
      setError(errorMessage(caught))
      setBusy(false)
    }
  }

  return (
    <Frame>
      <h1 className="text-3xl">Create your account</h1>
      <p className="mt-2 text-sm leading-relaxed text-ink-500">
        This makes a private space for the two of you. Afterwards you can send your partner a link
        so they join from their own phone.
      </p>

      <form onSubmit={submit} className="mt-7 space-y-4">
        <div>
          <label className="label" htmlFor="signup-name">
            Your name
          </label>
          <input
            id="signup-name"
            className="field"
            value={name}
            onChange={(event) => setName(event.target.value)}
            maxLength={80}
            required
          />
        </div>
        <div>
          <label className="label" htmlFor="signup-email">
            Email
          </label>
          <input
            id="signup-email"
            className="field"
            type="email"
            autoComplete="email"
            value={email}
            onChange={(event) => setEmail(event.target.value)}
            required
          />
        </div>
        <div>
          <label className="label" htmlFor="signup-password">
            Password
          </label>
          <input
            id="signup-password"
            className="field"
            type="password"
            autoComplete="new-password"
            minLength={10}
            value={password}
            onChange={(event) => setPassword(event.target.value)}
            required
          />
          <p className="mt-1.5 text-xs text-ink-400">
            At least 10 characters. A short phrase you will not forget is better than a single
            complicated word.
          </p>
        </div>
        <div>
          <label className="label" htmlFor="signup-language">
            Your language
          </label>
          <LanguagePicker id="signup-language" value={language} onChange={setLanguage} />
        </div>
        <div>
          <label className="label" htmlFor="signup-space">
            Space name <span className="font-normal text-ink-400">(optional)</span>
          </label>
          <input
            id="signup-space"
            className="field"
            placeholder="Aya & Bassem"
            value={spaceName}
            onChange={(event) => setSpaceName(event.target.value)}
            maxLength={120}
          />
        </div>
        {error && <p className="text-sm text-red-600">{error}</p>}
        <button type="submit" className="btn-primary w-full" disabled={busy}>
          {busy ? <Spinner /> : <Icon name="check" className="h-4 w-4" />}
          Create account
        </button>
      </form>

      <p className="mt-5 text-sm text-ink-500">
        Already have an account?{' '}
        <Link to="/signin" className="font-semibold text-mint-700 hover:text-mint-800">
          Sign in
        </Link>
      </p>
      <p className="mt-3 text-xs leading-relaxed text-ink-400">
        We do not ask for your email to be verified yet, so use an address you can check later.
      </p>
    </Frame>
  )
}

export function AcceptInvite() {
  const location = useLocation()
  // Rendered outside the routed layout, so the token comes from the path.
  const token = decodeURIComponent(location.pathname.replace(/^\/invite\//, ''))
  const { signUp } = useApp()
  const navigate = useNavigate()
  const [preview, setPreview] = useState<InvitePreview | null>(null)
  const [loadError, setLoadError] = useState<string | null>(null)
  const [name, setName] = useState('')
  const [email, setEmail] = useState('')
  const [password, setPassword] = useState('')
  const [language, setLanguage] = useState<Language>('en')
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState<string | null>(null)

  useEffect(() => {
    if (!token) {
      setLoadError('This invitation link is incomplete.')
      return
    }
    api<InvitePreview>(`/invites/${encodeURIComponent(token)}`)
      .then(setPreview)
      .catch((caught) => setLoadError(errorMessage(caught)))
  }, [token])

  const submit = async (event: React.FormEvent) => {
    event.preventDefault()
    setBusy(true)
    setError(null)
    try {
      await signUp({
        email: email.trim(),
        password,
        display_name: name.trim(),
        language,
        invite_token: token,
      })
      navigate('/')
    } catch (caught) {
      setError(errorMessage(caught))
      setBusy(false)
    }
  }

  if (loadError) {
    return (
      <Frame>
        <h1 className="text-3xl">This link does not work</h1>
        <p className="mt-2 text-sm leading-relaxed text-ink-500">{loadError}</p>
        <p className="mt-4 text-sm text-ink-500">
          Ask your partner for a fresh invitation from their Settings page.
        </p>
      </Frame>
    )
  }

  if (!preview) {
    return (
      <Frame>
        <Spinner className="h-6 w-6 text-mint-600" />
      </Frame>
    )
  }

  return (
    <Frame>
      <h1 className="text-3xl">Join {preview.couple_name}</h1>
      <p className="mt-2 text-sm leading-relaxed text-ink-500">
        {preview.invited_by ? `${preview.invited_by} invited you` : 'You were invited'} to a shared
        space. Make your own account: your sign-in and your private notes stay yours.
      </p>

      <form onSubmit={submit} className="mt-7 space-y-4">
        <div>
          <label className="label" htmlFor="invite-name">
            Your name
          </label>
          <input
            id="invite-name"
            className="field"
            value={name}
            onChange={(event) => setName(event.target.value)}
            maxLength={80}
            required
          />
        </div>
        <div>
          <label className="label" htmlFor="invite-email">
            Email
          </label>
          <input
            id="invite-email"
            className="field"
            type="email"
            autoComplete="email"
            value={email}
            onChange={(event) => setEmail(event.target.value)}
            required
          />
        </div>
        <div>
          <label className="label" htmlFor="invite-password">
            Password
          </label>
          <input
            id="invite-password"
            className="field"
            type="password"
            autoComplete="new-password"
            minLength={10}
            value={password}
            onChange={(event) => setPassword(event.target.value)}
            required
          />
        </div>
        <div>
          <label className="label" htmlFor="invite-language">
            Your language
          </label>
          <LanguagePicker id="invite-language" value={language} onChange={setLanguage} />
        </div>
        {error && <p className="text-sm text-red-600">{error}</p>}
        <button type="submit" className="btn-primary w-full" disabled={busy}>
          {busy ? <Spinner /> : <Icon name="check" className="h-4 w-4" />}
          Join this space
        </button>
      </form>

      <p className="mt-5 text-sm text-ink-500">
        Already have an account?{' '}
        <Link
          to={`/signin?invite=${token}`}
          className="font-semibold text-mint-700 hover:text-mint-800"
        >
          Sign in to join
        </Link>
      </p>
      <p className="mt-3 text-xs leading-relaxed text-ink-400">
        This invitation works once and expires {new Date(preview.expires_at).toLocaleDateString()}.
      </p>
    </Frame>
  )
}
