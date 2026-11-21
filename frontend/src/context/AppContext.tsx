import {
  createContext,
  useCallback,
  useContext,
  useEffect,
  useMemo,
  useState,
  type ReactNode,
} from 'react'
import { api, authStore } from '../lib/api'
import type { Couple, Health, Language, Profile } from '../lib/types'

interface BootstrapPayload {
  couple_name: string
  partner_a_name: string
  partner_b_name: string
  partner_a_language: Language
  partner_b_language: Language
}

interface AppValue {
  ready: boolean
  initialized: boolean
  couple: Couple | null
  profiles: Profile[]
  activeProfile: Profile | null
  partner: Profile | null
  token: string | null
  needsUnlock: boolean
  health: Health | null
  refreshStatus: () => Promise<void>
  refreshProfiles: () => Promise<void>
  bootstrap: (payload: BootstrapPayload) => Promise<void>
  switchProfile: (id: number) => void
  unlock: (id: number, pin: string) => Promise<void>
  signOut: () => void
  applyProfileUpdate: (profile: Profile) => void
}

const AppContext = createContext<AppValue | null>(null)

interface StatusResponse {
  initialized: boolean
  couple: Couple | null
  profiles: Profile[]
}

export function AppProvider({ children }: { children: ReactNode }) {
  const [ready, setReady] = useState(false)
  const [initialized, setInitialized] = useState(false)
  const [couple, setCouple] = useState<Couple | null>(null)
  const [profiles, setProfiles] = useState<Profile[]>([])
  const [activeId, setActiveId] = useState<number | null>(() => authStore.activeId())
  const [tokenMap, setTokenMap] = useState(() => authStore.tokens())
  const [health, setHealth] = useState<Health | null>(null)

  const refreshStatus = useCallback(async () => {
    const [status, healthInfo] = await Promise.all([
      api<StatusResponse>('/bootstrap/status'),
      api<Health>('/health').catch(() => null),
    ])
    setInitialized(status.initialized)
    setCouple(status.couple)
    setProfiles(status.profiles)
    setHealth(healthInfo)
    if (status.initialized) {
      const stored = authStore.activeId()
      const candidate = status.profiles.find((profile) => profile.id === stored) ?? status.profiles[0]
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
    window.addEventListener('harmony:unauthorized', onUnauthorized)
    return () => window.removeEventListener('harmony:unauthorized', onUnauthorized)
  }, [])

  const activeProfile = useMemo(
    () => profiles.find((profile) => profile.id === activeId) ?? null,
    [profiles, activeId],
  )
  const partner = useMemo(
    () => profiles.find((profile) => profile.id !== activeId) ?? null,
    [profiles, activeId],
  )
  const tokenEntry = activeId !== null ? tokenMap[String(activeId)] : undefined
  const token = tokenEntry?.token ?? null
  const needsUnlock = Boolean(
    activeProfile && (!tokenEntry || (activeProfile.pin_enabled && !tokenEntry.pinVerified)),
  )

  const refreshProfiles = useCallback(async () => {
    const status = await api<StatusResponse>('/bootstrap/status')
    setProfiles(status.profiles)
    setCouple(status.couple)
    setInitialized(status.initialized)
  }, [])

  const bootstrap = useCallback(async (payload: BootstrapPayload) => {
    const response = await api<{
      couple: Couple
      profiles: Profile[]
      tokens: Record<string, string>
    }>('/bootstrap', { method: 'POST', body: payload })
    Object.entries(response.tokens).forEach(([profileId, value]) => {
      authStore.setToken(Number(profileId), { token: value, pinVerified: false })
    })
    const firstProfile = response.profiles[0]
    if (firstProfile) {
      authStore.setActive(firstProfile.id)
      setActiveId(firstProfile.id)
    }
    setTokenMap(authStore.tokens())
    setCouple(response.couple)
    setProfiles(response.profiles)
    setInitialized(true)
  }, [])

  const switchProfile = useCallback((id: number) => {
    authStore.setActive(id)
    setActiveId(id)
    setTokenMap(authStore.tokens())
  }, [])

  const unlock = useCallback(async (id: number, pin: string) => {
    const response = await api<{ token: string; profile: Profile }>(`/profiles/${id}/unlock`, {
      method: 'POST',
      body: { pin },
    })
    authStore.setToken(id, { token: response.token, pinVerified: true })
    authStore.setActive(id)
    setTokenMap(authStore.tokens())
    setActiveId(id)
  }, [])

  const signOut = useCallback(() => {
    authStore.clearAll()
    setTokenMap({})
    setActiveId(null)
  }, [])

  const applyProfileUpdate = useCallback((profile: Profile) => {
    setProfiles((current) => current.map((item) => (item.id === profile.id ? profile : item)))
  }, [])

  const value: AppValue = {
    ready,
    initialized,
    couple,
    profiles,
    activeProfile,
    partner,
    token,
    needsUnlock,
    health,
    refreshStatus,
    refreshProfiles,
    bootstrap,
    switchProfile,
    unlock,
    signOut,
    applyProfileUpdate,
  }

  return <AppContext.Provider value={value}>{children}</AppContext.Provider>
}

export function useApp(): AppValue {
  const context = useContext(AppContext)
  if (!context) throw new Error('useApp must be used inside AppProvider')
  return context
}
