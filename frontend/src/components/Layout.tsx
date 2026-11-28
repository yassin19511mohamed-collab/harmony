import { useEffect, useRef, useState, type ReactNode } from 'react'
import { NavLink, useNavigate } from 'react-router-dom'
import { useApp } from '../context/AppContext'
import { Icon, Disclaimer } from './ui'

const NAV = [
  { to: '/', label: 'Dashboard', icon: 'home', end: true },
  { to: '/rooms', label: 'Rooms', icon: 'chat' },
  { to: '/reports', label: 'Reports', icon: 'book' },
  { to: '/memories', label: 'Memories', icon: 'leaf' },
  { to: '/settings', label: 'Settings', icon: 'settings' },
]

function ProfileSwitcher() {
  const { profiles, activeProfile, partner, switchProfile } = useApp()
  const [open, setOpen] = useState(false)
  const ref = useRef<HTMLDivElement>(null)

  useEffect(() => {
    const onClick = (event: MouseEvent) => {
      if (ref.current && !ref.current.contains(event.target as Node)) setOpen(false)
    }
    document.addEventListener('mousedown', onClick)
    return () => document.removeEventListener('mousedown', onClick)
  }, [])

  if (!activeProfile) return null
  const initial = activeProfile.display_name.slice(0, 1).toUpperCase()

  return (
    <div className="relative" ref={ref}>
      <button
        type="button"
        onClick={() => setOpen((value) => !value)}
        className="flex w-full items-center gap-3 rounded-2xl border border-mint-100 bg-white px-3 py-2.5 text-left transition hover:border-mint-200"
        aria-haspopup="menu"
        aria-expanded={open}
      >
        <span className="flex h-9 w-9 items-center justify-center rounded-xl bg-mint-100 text-sm font-bold text-mint-700">
          {initial}
        </span>
        <span className="min-w-0 flex-1">
          <span className="block truncate text-sm font-semibold">{activeProfile.display_name}</span>
          <span className="block truncate text-xs text-ink-400">
            {partner ? `with ${partner.display_name}` : 'Your profile'}
          </span>
        </span>
        <Icon name="chevron" className={`h-4 w-4 text-ink-400 transition ${open ? 'rotate-90' : ''}`} />
      </button>

      {open && (
        <div className="absolute bottom-full left-0 z-30 mb-2 w-full overflow-hidden rounded-2xl border border-mint-100 bg-white p-1.5 shadow-lift">
          <p className="px-3 py-2 text-[11px] font-semibold uppercase tracking-wide text-ink-400">
            Continue as
          </p>
          {profiles.map((profile) => (
            <button
              key={profile.id}
              type="button"
              onClick={() => {
                switchProfile(profile.id)
                setOpen(false)
              }}
              className="flex w-full items-center gap-3 rounded-xl px-3 py-2 text-left text-sm hover:bg-mint-50"
            >
              <span className="flex h-7 w-7 items-center justify-center rounded-lg bg-mint-100 text-xs font-bold text-mint-700">
                {profile.display_name.slice(0, 1).toUpperCase()}
              </span>
              <span className="flex-1 truncate">{profile.display_name}</span>
              {profile.pin_enabled && <Icon name="lock" className="h-3.5 w-3.5 text-ink-400" />}
              {profile.id === activeProfile.id && (
                <Icon name="check" className="h-4 w-4 text-mint-600" />
              )}
            </button>
          ))}
        </div>
      )}
    </div>
  )
}

function Brand() {
  return (
    <NavLink to="/" className="flex items-center gap-2.5 px-1">
      <span className="flex h-9 w-9 items-center justify-center rounded-xl bg-mint-600 text-white shadow-soft">
        <Icon name="leaf" className="h-5 w-5" strokeWidth={1.6} />
      </span>
      <span className="font-display text-xl font-semibold tracking-tight">Harmony</span>
    </NavLink>
  )
}

export function Layout({ children }: { children: ReactNode }) {
  const navigate = useNavigate()
  const { activeProfile, partner, switchProfile, health } = useApp()

  return (
    <div className="min-h-screen bg-sand">
      <aside className="fixed inset-y-0 left-0 z-20 hidden w-[264px] flex-col border-r border-mint-100 bg-white/70 px-4 py-6 backdrop-blur lg:flex">
        <Brand />
        <nav className="mt-8 flex flex-1 flex-col gap-1">
          {NAV.map((item) => (
            <NavLink
              key={item.to}
              to={item.to}
              end={item.end}
              className={({ isActive }) =>
                `flex items-center gap-3 rounded-2xl px-3.5 py-2.5 text-sm font-medium transition ${
                  isActive
                    ? 'bg-mint-100 text-mint-800'
                    : 'text-ink-500 hover:bg-mint-50 hover:text-ink-900'
                }`
              }
            >
              <Icon name={item.icon} className="h-[18px] w-[18px]" />
              {item.label}
            </NavLink>
          ))}
        </nav>

        <div className="mt-6 space-y-4">
          {partner ? (
            <button
              type="button"
              onClick={() => switchProfile(partner.id)}
              className="flex w-full items-center gap-2 rounded-2xl border border-dashed border-mint-200 px-3 py-2.5 text-left text-xs text-ink-500 transition hover:border-mint-300 hover:text-ink-900"
            >
              <Icon name="users" className="h-4 w-4 text-mint-600" />
              <span className="flex-1">
                Switch to <span className="font-semibold">{partner.display_name}</span>
              </span>
              <Icon name="arrow" className="h-3.5 w-3.5" />
            </button>
          ) : (
            <NavLink
              to="/settings"
              className="flex w-full items-center gap-2 rounded-2xl border border-dashed border-mint-200 px-3 py-2.5 text-xs text-ink-500 transition hover:border-mint-300 hover:text-ink-900"
            >
              <Icon name="plus" className="h-4 w-4 text-mint-600" />
              <span className="flex-1">Invite your partner</span>
              <Icon name="arrow" className="h-3.5 w-3.5" />
            </NavLink>
          )}
          <ProfileSwitcher />
          {health && (
            <p className="px-1 text-[11px] text-ink-400">
              AI: {health.ai_provider} · API {health.version}
            </p>
          )}
          <Disclaimer />
        </div>
      </aside>

      <header className="sticky top-0 z-20 flex items-center justify-between border-b border-mint-100 bg-white/85 px-4 py-3 backdrop-blur lg:hidden">
        <Brand />
        <div className="flex min-w-0 items-center gap-2">
          {partner && (
            <button
              type="button"
              onClick={() => switchProfile(partner.id)}
              className="flex items-center gap-1.5 rounded-full border border-mint-200 px-3 py-1.5 text-xs font-semibold text-ink-600"
            >
              <Icon name="users" className="h-3.5 w-3.5 shrink-0 text-mint-600" />
              <span className="max-w-[7rem] truncate">{partner.display_name}</span>
            </button>
          )}
          <button
            type="button"
            onClick={() => navigate('/settings')}
            className="flex h-9 w-9 items-center justify-center rounded-full bg-mint-100 text-sm font-bold text-mint-700"
            aria-label="Settings"
          >
            {activeProfile?.display_name.slice(0, 1).toUpperCase()}
          </button>
        </div>
      </header>

      <div className="lg:pl-[264px]">
        <main className="mx-auto w-full max-w-[1600px] px-4 pb-28 pt-6 sm:px-6 lg:pb-14 lg:pt-10 lg:pr-8 2xl:px-12">
          {children}
        </main>
      </div>

      <nav className="fixed inset-x-0 bottom-0 z-20 border-t border-mint-100 bg-white/95 px-2 pb-[env(safe-area-inset-bottom)] backdrop-blur lg:hidden">
        <div className="flex items-center justify-around">
          {NAV.slice(0, 5).map((item) => (
            <NavLink
              key={item.to}
              to={item.to}
              end={item.end}
              className={({ isActive }) =>
                `flex flex-1 flex-col items-center gap-1 py-2.5 text-[10px] font-medium transition ${
                  isActive ? 'text-mint-700' : 'text-ink-400'
                }`
              }
            >
              <Icon name={item.icon} className="h-5 w-5" />
              {item.label}
            </NavLink>
          ))}
        </div>
      </nav>
    </div>
  )
}
