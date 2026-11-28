import {
  createContext,
  useCallback,
  useContext,
  useEffect,
  useMemo,
  useState,
  type ReactNode,
} from 'react'
import { ApiError, api, authStore } from '../lib/api'
import { privateAuth } from '../lib/privateAuth'
import type {
  AccountInfo,
  AccountStatus,
  Couple,
  Health,
  Language,
  Profile,
  SessionPayload,
  Space,
} from '../lib/types'

interface BootstrapPayload {
  couple_name: string
  partner_a_name: string
  partner_b_name: string
  partner_a_language: Language
  partner_b_language: Language
}

export interface SignUpInput {
  email: string
  password: string
  display_name: string
  language: Language
  couple_name?: string
  invite_token?: string
}

interface AppValue {
  ready: boolean
  initialized: boolean
  couple: Space | null
  spaces: Space[]
  profiles: Profile[]
  activeProfile: Profile | null
  partner: Profile | null
  token: string | null
  privateToken: string | null
  apiToken: string | null
  needsUnlock: boolean
  health: Health | null
  account: AccountInfo | null
  seatsLeft: number | null
  partnerJoined: boolean
  refreshStatus: () => Promise<void>
  refreshProfiles: () => Promise<void>
  bootstrap: (payload: BootstrapPayload) => Promise<void>
  createSpace: (payload: BootstrapPayload) => Promise<void>
  switchProfile: (id: number) => void
  unlock: (id: number, pin: string) => Promise<{ pinRequired: boolean }>
  setPin: (id: number, pin: string) => Promise<void>
  relock: () => void
  signOut: () => void
  signOutEverywhere: () => Promise<void>
  signIn: (email: string, password: string) => Promise<void>
  signUp: (input: SignUpInput) => Promise<void>
  acceptInvite: (token: string) => Promise<void>
  createInvite: () => Promise<{ token: string; expires_at: string }>
  applyProfileUpdate: (profile: Profile) => void
}

const AppContext = createContext<AppValue | null>(null)

// Older servers answered with a single couple; keep the door working either way.
function legacySpaces(status: StatusResponse): Space[] {
  if (!status.couple) return []
  return [{ ...status.couple, profiles: status.profiles }]
}

interface StatusResponse {
  initialized: boolean
  couple: Couple | null
  profiles: Profile[]
  spaces?: Space[]
}

interface UnlockResponse {
  token: string
  private_token?: string | null
  pin_required?: boolean
  profile: Profile
}

export function AppProvider({ children }: { children: ReactNode }) {
  const [ready, setReady] = useState(false)
  const [initialized, setInitialized] = useState(false)
  const [spaces, setSpaces] = useState<Space[]>([])
  const [activeId, setActiveId] = useState<number | null>(() => authStore.activeId())
  const [tokenMap, setTokenMap] = useState(() => authStore.tokens())
  // privateAuth is the source of truth; the revision only forces a re-render.
  const [authRevision, setAuthRevision] = useState(0)
  const [health, setHealth] = useState<Health | null>(null)
  const [account, setAccount] = useState<AccountInfo | null>(null)
  const [seatsLeft, setSeatsLeft] = useState<number | null>(null)
  const [partnerJoined, setPartnerJoined] = useState(false)

  const refreshStatus = useCallback(async () => {
    // A signed-in account's space follows the token, not this browser, so the
    // stored token travels with the status call.
    const storedId = authStore.activeId()
    const storedToken =
      storedId !== null ? (authStore.tokens()[String(storedId)]?.token ?? null) : null
    const [status, healthInfo, me] = await Promise.all([
      api<StatusResponse>('/bootstrap/status', { token: storedToken }),
      api<Health>('/health').catch(() => null),
      storedToken
        ? api<AccountStatus>('/auth/me', { token: storedToken }).catch((caught: unknown) => {
            // A revoked or expired token should not leave a dead session behind.
            if (caught instanceof ApiError && caught.status === 401) authStore.clearToken(storedId!)
            return null
          })
        : Promise.resolve(null),
    ])
    setAccount(me?.account ?? null)
    setSeatsLeft(me?.seats_left ?? null)
    setPartnerJoined(me?.partner_joined ?? false)
    const nextSpaces = status.spaces ?? legacySpaces(status)
    setInitialized(status.initialized)
    setSpaces(nextSpaces)
    setHealth(healthInfo)
    if (status.initialized) {
      const stored = authStore.activeId()
      const everyone = nextSpaces.flatMap((space) => space.profiles)
      const candidate = everyone.find((profile) => profile.id === stored) ?? everyone[0]
      setActiveId(candidate ? candidate.id : null)
      if (candidate) authStore.setActive(candidate.id)
    }
  }, [])

  useEffect(() => {
    refreshStatus()
      .catch(() => undefined)
      .finally(() => setReady(true))
  }, [refreshStatus])

  useEffect(() => {
    const onUnauthorized = () => {
      privateAuth.clearAll()
      setAuthRevision((n) => n + 1)
      setActiveId((current) => {
        if (current !== null) {
          const tokens = authStore.tokens()
          delete tokens[String(current)]
          localStorage.setItem('harmony.tokens.v1', JSON.stringify(tokens))
          setTokenMap({ ...tokens })
        }
        return current
      })
    }
    // A stale or expired private token: drop it and send the user back to unlock.
    const onPrivateRequired = () => {
      privateAuth.clearAll()
      setAuthRevision((n) => n + 1)
    }
    window.addEventListener('harmony:unauthorized', onUnauthorized)
    window.addEventListener('harmony:private-required', onPrivateRequired)
    return () => {
      window.removeEventListener('harmony:unauthorized', onUnauthorized)
      window.removeEventListener('harmony:private-required', onPrivateRequired)
    }
  }, [])

  const activeProfile = useMemo(
    () =>
      spaces.flatMap((space) => space.profiles).find((profile) => profile.id === activeId) ?? null,
    [spaces, activeId],
  )
  // The active profile decides which space is in view, so switching to a
  // profile that belongs to another couple can never mix their rooms.
  const couple = useMemo(
    () => spaces.find((space) => space.id === activeProfile?.couple_id) ?? null,
    [spaces, activeProfile],
  )
  const profiles = useMemo(() => couple?.profiles ?? [], [couple])
  const partner = useMemo(
    () => profiles.find((profile) => profile.id !== activeId) ?? null,
    [profiles, activeId],
  )
  const tokenEntry = activeId !== null ? tokenMap[String(activeId)] : undefined
  const token = tokenEntry?.token ?? null
  const privateToken = useMemo(
    () => (activeId !== null ? privateAuth.get(activeId) : null),
    [activeId, authRevision],
  )
  // Private-scope tokens also satisfy ordinary endpoints, so prefer them.
  const apiToken = privateToken ?? token
  const needsUnlock = Boolean(activeProfile && (!tokenEntry || !privateToken))

  const refreshProfiles = useCallback(async () => {
    const status = await api<StatusResponse>('/bootstrap/status')
    setSpaces(status.spaces ?? legacySpaces(status))
    setInitialized(status.initialized)
  }, [])

  const openSpace = useCallback(
    async (path: string, payload: BootstrapPayload) => {
      const response = await api<{
        couple: Couple
        profiles: Profile[]
        tokens: Record<string, string>
      }>(path, { method: 'POST', body: payload })
      Object.entries(response.tokens).forEach(([profileId, value]) => {
        authStore.setToken(Number(profileId), { token: value })
      })
      const firstProfile = response.profiles[0]
      if (firstProfile) {
        authStore.setActive(firstProfile.id)
        setActiveId(firstProfile.id)
      }
      setTokenMap(authStore.tokens())
      setInitialized(true)
      await refreshStatus()
    },
    [refreshStatus],
  )

  const bootstrap = useCallback(
    async (payload: BootstrapPayload) => openSpace('/bootstrap', payload),
    [openSpace],
  )

  // Another couple on the same device: separate rooms, reports and tokens.
  const createSpace = useCallback(
    async (payload: BootstrapPayload) => openSpace('/spaces', payload),
    [openSpace],
  )

  const applyProfileUpdate = useCallback((profile: Profile) => {
    setSpaces((current) =>
      current.map((space) => ({
        ...space,
        profiles: space.profiles.map((item) => (item.id === profile.id ? profile : item)),
      })),
    )
  }, [])

  const switchProfile = useCallback((id: number) => {
    // Private authorization never follows a profile switch: the next profile
    // must unlock (or continue) on its own.
    privateAuth.clearAll()
    setAuthRevision((n) => n + 1)
    authStore.setActive(id)
    setActiveId(id)
    setTokenMap(authStore.tokens())
  }, [])

  const unlock = useCallback(async (id: number, pin: string) => {
    const response = await api<UnlockResponse>(`/profiles/${id}/unlock`, {
      method: 'POST',
      body: { pin },
    })
    authStore.setToken(id, { token: response.token })
    privateAuth.clearAll()
    // A profile without a PIN receives no private token: private content stays
    // closed until the owner sets one.
    if (response.private_token) privateAuth.set(id, response.private_token)
    setAuthRevision((n) => n + 1)
    authStore.setActive(id)
    setTokenMap(authStore.tokens())
    setActiveId(id)
    if (response.profile) applyProfileUpdate(response.profile)
    return { pinRequired: Boolean(response.pin_required) }
  }, [applyProfileUpdate])

  const setPin = useCallback(
    async (id: number, pin: string) => {
      // Private content is closed until a PIN exists, so the first PIN is the
      // one write the server accepts with an ordinary token. A PIN-less profile
      // can always obtain that token from unlock, even after localStorage was
      // cleared, so the owner can never be locked out of their own profile.
      let ordinary = authStore.tokens()[String(id)]?.token ?? null
      if (!ordinary) {
        const opened = await api<UnlockResponse>(`/profiles/${id}/unlock`, {
          method: 'POST',
          body: { pin: '' },
        })
        ordinary = opened.token
        authStore.setToken(id, { token: opened.token })
        setTokenMap(authStore.tokens())
      }
      const response = await api<{ profile: Profile }>(`/profiles/${id}/pin`, {
        method: 'POST',
        body: { pin },
        token: ordinary,
      })
      applyProfileUpdate(response.profile)
      await unlock(id, pin)
    },
    [applyProfileUpdate, unlock],
  )

  const relock = useCallback(() => {
    privateAuth.clearAll()
    setAuthRevision((n) => n + 1)
  }, [])

  const signOut = useCallback(() => {
    authStore.clearAll()
    privateAuth.clearAll()
    setAuthRevision((n) => n + 1)
    setTokenMap({})
    setActiveId(null)
    setAccount(null)
    setSeatsLeft(null)
    setPartnerJoined(false)
  }, [])

  const applySession = useCallback(
    async (session: SessionPayload) => {
      // The account proves who this is; the profile token is what the rest of
      // the API already understands, so nothing downstream had to change.
      authStore.setToken(session.profile.id, { token: session.token })
      authStore.setActive(session.profile.id)
      privateAuth.clearAll()
      setAuthRevision((n) => n + 1)
      setTokenMap(authStore.tokens())
      setActiveId(session.profile.id)
      setAccount(session.account)
      setSeatsLeft(session.seats_left)
      setPartnerJoined(session.partner_joined)
      await refreshStatus()
    },
    [refreshStatus],
  )

  const signIn = useCallback(
    async (email: string, password: string) => {
      const session = await api<SessionPayload>('/auth/login', {
        method: 'POST',
        body: { email, password },
      })
      await applySession(session)
    },
    [applySession],
  )

  const signUp = useCallback(
    async (input: SignUpInput) => {
      const session = await api<SessionPayload>('/auth/signup', {
        method: 'POST',
        body: input,
      })
      await applySession(session)
    },
    [applySession],
  )

  const acceptInvite = useCallback(
    async (inviteToken: string) => {
      const session = await api<SessionPayload>(`/invites/${inviteToken}/accept`, {
        method: 'POST',
        token: apiToken,
      })
      await applySession(session)
    },
    [apiToken, applySession],
  )

  const signOutEverywhere = useCallback(async () => {
    await api('/auth/logout-all', { method: 'POST', token: apiToken })
    signOut()
  }, [apiToken, signOut])

  const createInvite = useCallback(async () => {
    return api<{ token: string; expires_at: string }>('/invites', {
      method: 'POST',
      token: apiToken,
    })
  }, [apiToken])

  const value: AppValue = {
    ready,
    initialized,
    couple,
    spaces,
    profiles,
    activeProfile,
    partner,
    token,
    privateToken,
    apiToken,
    needsUnlock,
    health,
    account,
    seatsLeft,
    partnerJoined,
    refreshStatus,
    refreshProfiles,
    bootstrap,
    createSpace,
    switchProfile,
    unlock,
    setPin,
    relock,
    signOut,
    signOutEverywhere,
    signIn,
    signUp,
    acceptInvite,
    createInvite,
    applyProfileUpdate,
  }

  return <AppContext.Provider value={value}>{children}</AppContext.Provider>
}

export function useApp(): AppValue {
  const context = useContext(AppContext)
  if (!context) throw new Error('useApp must be used inside AppProvider')
  return context
}
