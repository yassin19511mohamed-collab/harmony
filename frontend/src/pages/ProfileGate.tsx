import { useState } from 'react'
import { Link } from 'react-router-dom'
import { useApp } from '../context/AppContext'
import { errorMessage } from '../lib/api'
import { Disclaimer, Icon, Spinner } from '../components/ui'

export function ProfileGate() {
  const { spaces, switchProfile } = useApp()

  return (
    <div className="flex min-h-screen items-center justify-center bg-sand px-5 py-12">
      <div className="w-full max-w-lg rise-in">
        <div className="mb-8 flex items-center gap-2.5">
          <span className="flex h-9 w-9 items-center justify-center rounded-xl bg-mint-600 text-white">
            <Icon name="leaf" className="h-5 w-5" />
          </span>
          <span className="font-display text-xl font-semibold">Harmony</span>
        </div>
        <h1 className="text-3xl">Who's here?</h1>
        <p className="mt-2 text-sm text-ink-500">
          Each profile keeps its own private topics and notes.
        </p>

        <div className="mt-8 space-y-8">
          {spaces.map((space) => (
            <div key={space.id}>
              {spaces.length > 1 && (
                <p className="mb-2 text-xs font-semibold uppercase tracking-wide text-ink-400">
                  {space.name}
                </p>
              )}
              <div className="space-y-3">
                {space.profiles.map((profile) => (
                  <button
                    key={profile.id}
                    type="button"
                    onClick={() => switchProfile(profile.id)}
                    className="group flex w-full items-center gap-4 rounded-3xl border border-mint-100 bg-white px-5 py-4 text-left shadow-soft transition hover:border-mint-300 hover:shadow-lift"
                  >
                    <span className="flex h-12 w-12 shrink-0 items-center justify-center rounded-2xl bg-mint-100 text-lg font-bold text-mint-700">
                      {profile.display_name.slice(0, 1).toUpperCase()}
                    </span>
                    <span className="min-w-0 flex-1">
                      <span className="block truncate font-semibold">{profile.display_name}</span>
                      <span className="block text-xs text-ink-400">
                        {profile.pin_enabled ? 'PIN protected' : 'No PIN set'}
                      </span>
                    </span>
                    {profile.pin_enabled && <Icon name="lock" className="h-4 w-4 text-ink-400" />}
                    <Icon
                      name="arrow"
                      className="h-4 w-4 text-ink-300 transition group-hover:text-mint-600"
                    />
                  </button>
                ))}
              </div>
            </div>
          ))}
        </div>

        <Link to="/new-profiles" className="btn-ghost mt-4 w-full text-sm">
          <Icon name="plus" className="h-4 w-4" />
          Add new profiles
        </Link>
        <Link to="/signin" className="btn-ghost mt-2 w-full text-sm">
          <Icon name="arrow" className="h-4 w-4" />
          Sign in with an account
        </Link>
        <Disclaimer className="mt-6" />
      </div>
    </div>
  )
}

export function UnlockScreen() {
  const { activeProfile, partner, unlock, setPin: savePin, switchProfile } = useApp()
  const [pin, setPin] = useState('')
  const [confirmPin, setConfirmPin] = useState('')
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState<string | null>(null)

  if (!activeProfile) return null

  // Without a PIN there is no private access at all: the profile's notes stay
  // closed until its owner creates one. This is the only way in, and it is
  // deliberately not something the other partner can do for them.
  const needsPinSetup = !activeProfile.pin_enabled

  const submit = async (event: React.FormEvent) => {
    event.preventDefault()
    setError(null)
    if (needsPinSetup) {
      if (pin.length < 4) {
        setError('Choose a PIN with at least 4 characters.')
        return
      }
      if (pin !== confirmPin) {
        setError('The two PINs do not match.')
        return
      }
    }
    setBusy(true)
    try {
      if (needsPinSetup) await savePin(activeProfile.id, pin)
      else await unlock(activeProfile.id, pin)
    } catch (caught) {
      setError(errorMessage(caught))
    } finally {
      setBusy(false)
    }
  }

  return (
    <div className="flex min-h-screen items-center justify-center bg-sand px-5 py-12">
      <div className="w-full max-w-sm text-center rise-in">
        <span className="mx-auto flex h-16 w-16 items-center justify-center rounded-3xl bg-mint-100 text-xl font-bold text-mint-700">
          {activeProfile.display_name.slice(0, 1).toUpperCase()}
        </span>
        <h1 className="mt-5 text-2xl">Welcome back, {activeProfile.display_name}</h1>
        <p className="mt-2 text-sm text-ink-500">
          {needsPinSetup
            ? 'Choose a PIN to open this profile. Your private topics and notes stay closed until you do.'
            : 'Enter your PIN to open this profile.'}
        </p>

        <form onSubmit={submit} className="mt-6 space-y-3">
          <input
            className={
              needsPinSetup
                ? 'field text-center'
                : 'field text-center text-lg tracking-[0.4em]'
            }
            type="password"
            inputMode="numeric"
            autoFocus
            placeholder={needsPinSetup ? 'New PIN — 4 or more characters' : '••••'}
            value={pin}
            onChange={(event) => setPin(event.target.value)}
            maxLength={32}
          />
          {needsPinSetup && (
            <>
              <input
                className="field text-center"
                type="password"
                inputMode="numeric"
                placeholder="Repeat PIN"
                value={confirmPin}
                onChange={(event) => setConfirmPin(event.target.value)}
                maxLength={32}
              />
              <p className="text-left text-xs leading-relaxed text-ink-400">
                Choose a PIN only you know. It is the only way into your private notes on this
                device.
              </p>
            </>
          )}
          {error && <p className="text-sm text-red-600">{error}</p>}
          <button type="submit" className="btn-primary w-full" disabled={busy}>
            {busy ? <Spinner /> : <Icon name="lock" className="h-4 w-4" />}
            {needsPinSetup ? 'Set PIN and continue' : 'Unlock'}
          </button>
        </form>

        {partner && (
          <button
            type="button"
            onClick={() => switchProfile(partner.id)}
            className="btn-ghost mt-2 w-full text-sm"
          >
            Continue as {partner.display_name} instead
          </button>
        )}
        <div className="mt-6 border-t border-mint-100 pt-4">
          <Link to="/new-profiles" className="btn-ghost w-full text-sm">
            <Icon name="plus" className="h-4 w-4" />
            Add new profiles
          </Link>
          <p className="mt-2 text-xs leading-relaxed text-ink-400">
            Someone else using this device gets their own space, PIN and private notes.
          </p>
        </div>
        <p className="mt-4 text-xs leading-relaxed text-ink-400">
          A PIN is a convenience lock, not strong security. Anyone with full access to this device
          could bypass it.
        </p>
      </div>
    </div>
  )
}
