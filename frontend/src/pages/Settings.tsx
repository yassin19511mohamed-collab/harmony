import { useEffect, useState } from 'react'
import { Link } from 'react-router-dom'
import { useApp } from '../context/AppContext'
import { errorMessage } from '../lib/api'
import { useApi, useDocumentTitle } from '../lib/hooks'
import { LANGUAGES, languageLabel } from '../lib/languages'
import type { Language, Profile } from '../lib/types'
import { Badge, Disclaimer, Icon, PageHeader, Spinner } from '../components/ui'

export function Settings() {
  useDocumentTitle('Settings')
  const api = useApi()
  const {
    activeProfile,
    partner,
    profiles,
    couple,
    health,
    switchProfile,
    applyProfileUpdate,
    refreshProfiles,
    signOut,
    signOutEverywhere,
    createInvite,
    account,
    relock,
  } = useApp()

  const [displayName, setDisplayName] = useState(activeProfile?.display_name ?? '')
  const [language, setLanguage] = useState<Language>(activeProfile?.language ?? 'en')
  const [pin, setPin] = useState('')
  const [confirmText, setConfirmText] = useState('')
  const [busy, setBusy] = useState(false)
  const [inviteUrl, setInviteUrl] = useState<string | null>(null)
  const [inviteExpiry, setInviteExpiry] = useState<string | null>(null)
  const [accountPassword, setAccountPassword] = useState('')
  const [message, setMessage] = useState<string | null>(null)
  const [error, setError] = useState<string | null>(null)

  useEffect(() => {
    setDisplayName(activeProfile?.display_name ?? '')
    setLanguage(activeProfile?.language ?? 'en')
  }, [activeProfile])

  if (!activeProfile) return null

  const saveProfile = async (event: React.FormEvent) => {
    event.preventDefault()
    setBusy(true)
    setError(null)
    setMessage(null)
    try {
      const response = await api<{ profile: Profile }>(`/profiles/${activeProfile.id}`, {
        method: 'PATCH',
        body: { display_name: displayName, language },
      })
      applyProfileUpdate(response.profile)
      setMessage('Profile updated.')
    } catch (caught) {
      setError(errorMessage(caught))
    } finally {
      setBusy(false)
    }
  }

  const updatePin = async (clear = false) => {
    setBusy(true)
    setError(null)
    setMessage(null)
    try {
      const response = await api<{ profile: Profile }>(`/profiles/${activeProfile.id}`, {
        method: 'PATCH',
        body: clear ? { clear_pin: true } : { pin },
      })
      applyProfileUpdate(response.profile)
      setPin('')
      // Changing or removing the PIN invalidates the current private token, so
      // ask for the new PIN (or Continue) before private screens reopen.
      relock()
      setMessage(
        clear
          ? 'PIN removed. Continue to reopen this profile.'
          : 'PIN set. Unlock with your new PIN to continue.',
      )
    } catch (caught) {
      setError(errorMessage(caught))
    } finally {
      setBusy(false)
    }
  }

  const deleteMyData = async () => {
    if (confirmText !== 'DELETE') {
      setError('Type DELETE to confirm.')
      return
    }
    if (account && !accountPassword) {
      setError('Enter your password to close the account.')
      return
    }
    setBusy(true)
    setError(null)
    try {
      if (account) {
        await api('/auth/me', { method: 'DELETE', body: { password: accountPassword } })
      } else {
        await api('/me', { method: 'DELETE' })
      }
      signOut()
      await refreshProfiles()
    } catch (caught) {
      setError(errorMessage(caught))
      setBusy(false)
    }
  }

  const makeInvite = async () => {
    setBusy(true)
    setError(null)
    try {
      const invite = await createInvite()
      const url = `${window.location.origin}/invite/${invite.token}`
      setInviteUrl(url)
      setInviteExpiry(invite.expires_at)
      try {
        await navigator.clipboard.writeText(url)
        setMessage('Invitation link copied. Send it to your partner.')
      } catch {
        setMessage('Invitation link ready. Copy it below.')
      }
    } catch (caught) {
      setError(errorMessage(caught))
    } finally {
      setBusy(false)
    }
  }

  return (
    <div className="fade-in">
      <PageHeader
        eyebrow="Your account"
        title="Settings"
        description="Each profile has its own language, PIN and private notes. Your partner never sees your private topics."
      />

      <div className="grid gap-6 lg:grid-cols-[minmax(0,1.4fr)_minmax(0,1fr)]">
        <div className="space-y-6">
          <section className="card p-6">
            <h2 className="section-title">Profile</h2>
            <form onSubmit={saveProfile} className="mt-4 space-y-4">
              <div>
                <label className="label" htmlFor="display-name">
                  Display name
                </label>
                <input
                  id="display-name"
                  className="field"
                  value={displayName}
                  onChange={(event) => setDisplayName(event.target.value)}
                  maxLength={80}
                  required
                />
              </div>
              <div>
                <label className="label" htmlFor="language">
                  Preferred language
                </label>
                <select
                  id="language"
                  className="field"
                  value={language}
                  onChange={(event) => setLanguage(event.target.value as Language)}
                >
                  {LANGUAGES.map((item) => (
                    <option key={item.value} value={item.value}>
                      {item.native} — {item.label}
                    </option>
                  ))}
                </select>
                <p className="mt-1.5 text-xs text-ink-400">
                  Your language is saved and sent to the AI layer. The built-in offline provider
                  writes in English only; connect an Arabic-capable AI provider to use Arabic
                  questions and reports.
                </p>
              </div>
              <button type="submit" className="btn-primary" disabled={busy}>
                {busy ? <Spinner /> : <Icon name="check" className="h-4 w-4" />}
                Save profile
              </button>
            </form>
            <div className="mt-5 flex items-center justify-between border-t border-mint-50 pt-4">
              <div>
                <p className="text-sm font-medium">Your topics</p>
                <p className="mt-0.5 text-xs text-ink-400">
                  What you want to talk about, and what you share with your partner.
                </p>
              </div>
              <Link
                to="/onboarding"
                className="inline-flex items-center gap-1 text-sm font-semibold text-mint-700 hover:text-mint-800"
              >
                Review <Icon name="arrow" className="h-4 w-4" />
              </Link>
            </div>
          </section>

          <section className="card p-6">
            <div className="flex items-center justify-between">
              <h2 className="section-title">Profile PIN</h2>
              {activeProfile.pin_enabled ? <Badge tone="mint">PIN on</Badge> : <Badge tone="neutral">No PIN</Badge>}
            </div>
            <p className="mt-2 text-sm leading-relaxed text-ink-500">
              Your PIN is the only way into your private notes, and they stay closed until you set
              one. It is not strong security: anyone with full access to this device could bypass
              it. Use your phone or computer's own lock screen for real protection.
            </p>
            <div className="mt-4 flex flex-wrap gap-2">
              <input
                className="field max-w-[180px]"
                type="password"
                inputMode="numeric"
                placeholder="4–32 characters"
                value={pin}
                onChange={(event) => setPin(event.target.value)}
                maxLength={32}
              />
              <button
                type="button"
                className="btn-secondary"
                onClick={() => updatePin(false)}
                disabled={busy || pin.length < 4}
              >
                {activeProfile.pin_enabled ? 'Change PIN' : 'Set PIN'}
              </button>
              {activeProfile.pin_enabled && (
                <button type="button" className="btn-ghost" onClick={() => updatePin(true)} disabled={busy}>
                  Remove PIN
                </button>
              )}
            </div>
          </section>

          <section className="card p-6">
            <h2 className="section-title">Privacy and data</h2>
            <ul className="mt-4 space-y-3 text-sm text-ink-600">
              <li className="flex gap-2.5">
                <Icon name="lock" className="mt-0.5 h-4 w-4 shrink-0 text-mint-600" />
                Private topics and notes are only returned after you unlock this profile with your
                PIN. A profile without a PIN has no private access at all.
              </li>
              <li className="flex gap-2.5">
                <Icon name="users" className="mt-0.5 h-4 w-4 shrink-0 text-mint-600" />
                Shared memories need approval from both partners before either can see them.
              </li>
              <li className="flex gap-2.5">
                <Icon name="note" className="mt-0.5 h-4 w-4 shrink-0 text-mint-600" />
                Your answers stay in this room's history. Exact quotes appear in the joint report
                only when both of you agree; otherwise the report paraphrases.
              </li>
            </ul>
            {account && (
              <div className="mt-5 flex flex-wrap gap-2">
                <input
                  className="field max-w-[220px] border-red-200"
                  type="password"
                  autoComplete="current-password"
                  placeholder="Your password"
                  value={accountPassword}
                  onChange={(event) => setAccountPassword(event.target.value)}
                />
              </div>
            )}
            <div className="mt-5 rounded-2xl border border-red-100 bg-red-50/60 p-4">
              <p className="text-sm font-semibold text-red-700">Delete my data</p>
              <p className="mt-1 text-xs leading-relaxed text-red-600/80">
                {account
                  ? 'This closes your sign-in and removes your profile, private topics and private memories. Your partner keeps the shared history, without your profile attached.'
                  : 'This permanently removes your profile, private topics, private memories and safety checks. Joint reports remain for your partner, without your profile attached.'}
              </p>
              <div className="mt-3 flex flex-wrap gap-2">
                <input
                  className="field max-w-[180px] border-red-200"
                  placeholder="Type DELETE"
                  value={confirmText}
                  onChange={(event) => setConfirmText(event.target.value)}
                />
                <button type="button" className="btn-danger" onClick={deleteMyData} disabled={busy}>
                  {account ? 'Close my account' : 'Delete my data'}
                </button>
              </div>
            </div>
          </section>

          {message && (
            <p className="flex items-center gap-1.5 text-sm font-medium text-mint-700">
              <Icon name="check" className="h-4 w-4" /> {message}
            </p>
          )}
          {error && <p className="text-sm text-red-600">{error}</p>}
        </div>

        <div className="space-y-6">
          <section className="card p-6">
            <h2 className="section-title">Your space</h2>
            <p className="mt-1 text-sm text-ink-500">{couple?.name}</p>
            <ul className="mt-4 space-y-2">
              {profiles.map((profile) => (
                <li
                  key={profile.id}
                  className={`flex items-center gap-3 rounded-2xl border px-4 py-3 ${
                    profile.id === activeProfile.id ? 'border-mint-300 bg-mint-50' : 'border-mint-100'
                  }`}
                >
                  <span className="flex h-9 w-9 items-center justify-center rounded-xl bg-white text-sm font-bold text-mint-700 shadow-sm">
                    {profile.display_name.slice(0, 1).toUpperCase()}
                  </span>
                  <div className="min-w-0 flex-1">
                    <p className="truncate text-sm font-medium">{profile.display_name}</p>
                    <p className="text-xs text-ink-400">
                      {languageLabel(profile.language)}
                      {profile.pin_enabled ? ' · PIN' : ''}
                    </p>
                  </div>
                  {profile.id === activeProfile.id ? (
                    <Badge tone="mint">You</Badge>
                  ) : (
                    <button
                      type="button"
                      className="btn-secondary px-3 py-1.5 text-xs"
                      onClick={() => switchProfile(profile.id)}
                    >
                      Switch
                    </button>
                  )}
                </li>
              ))}
            </ul>
            {partner && (
              <p className="mt-4 text-xs leading-relaxed text-ink-400">
                Switching profiles never reveals the other person's private notes: each profile
                opens only with its own PIN.
              </p>
            )}
          </section>

          <section className="card p-6">
            <h2 className="section-title">AI and platform</h2>
            <dl className="mt-3 space-y-2 text-sm">
              <div className="flex justify-between gap-4">
                <dt className="text-ink-400">AI provider</dt>
                <dd className="font-medium">{health?.ai_provider ?? 'unknown'}</dd>
              </div>
              <div className="flex justify-between gap-4">
                <dt className="text-ink-400">API version</dt>
                <dd className="font-medium">{health?.version ?? '—'}</dd>
              </div>
              <div className="flex justify-between gap-4">
                <dt className="text-ink-400">Database</dt>
                <dd className="font-medium">{health?.database ?? '—'}</dd>
              </div>
            </dl>
            <p className="mt-3 text-xs leading-relaxed text-ink-400">
              Harmony uses a provider-independent AI layer. A local rule-based provider is used by
              default, so the app works without an API key or paid service.
            </p>
          </section>

          <section className="card p-6">
            <h2 className="section-title">Sign-in and devices</h2>
            {account ? (
              <>
                <p className="mt-1 text-sm text-ink-500">
                  Signed in as <span className="font-medium text-ink-700">{account.email}</span>
                </p>
                <p className="mt-2 text-xs leading-relaxed text-ink-400">
                  This account works on any phone or computer. Your PIN below still guards your
                  private notes on a shared device.
                </p>
              </>
            ) : (
              <p className="mt-1 text-xs leading-relaxed text-ink-400">
                This profile lives in this browser only. Create an account to sign in from your own
                phone as well.
              </p>
            )}

            <div className="mt-4 rounded-2xl border border-mint-100 bg-mint-50/60 p-4">
              <p className="text-sm font-semibold">
                {partner ? 'Your partner is here' : 'Invite your partner'}
              </p>
              <p className="mt-1 text-xs leading-relaxed text-ink-500">
                {partner
                  ? 'They have their own sign-in and their own private notes.'
                  : 'They join with their own sign-in, from their own phone. The link works once and expires in seven days.'}
              </p>
              {!partner && (
                <div className="mt-3">
                  <button type="button" className="btn-secondary text-xs" onClick={makeInvite} disabled={busy}>
                    <Icon name="users" className="h-4 w-4" /> Create invitation link
                  </button>
                  {inviteUrl && (
                    <div className="mt-3">
                      <input className="field text-xs" readOnly value={inviteUrl} onFocus={(event) => event.currentTarget.select()} />
                      {inviteExpiry && (
                        <p className="mt-1.5 text-xs text-ink-400">
                          Expires {new Date(inviteExpiry).toLocaleDateString()}. Anyone with this
                          link can take the second seat, so send it privately.
                        </p>
                      )}
                    </div>
                  )}
                </div>
              )}
            </div>

            {account && (
              <button type="button" className="btn-ghost mt-4 text-xs" onClick={() => void signOutEverywhere()}>
                <Icon name="logout" className="h-4 w-4" /> Sign out everywhere
              </button>
            )}
          </section>

          <section className="card p-6">
            <h2 className="section-title">Session</h2>
            <p className="mt-1 text-xs text-ink-400">
              Signing out clears the saved profile tokens on this device. Your data stays on the
              server.
            </p>
            <button type="button" className="btn-secondary mt-4" onClick={signOut}>
              <Icon name="logout" className="h-4 w-4" /> Sign out of this device
            </button>
          </section>

          <Disclaimer />
        </div>
      </div>
    </div>
  )
}
