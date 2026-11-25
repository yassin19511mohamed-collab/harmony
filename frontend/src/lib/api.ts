const API_BASE = (import.meta.env.VITE_API_BASE_URL as string | undefined) ?? ''

const TOKENS_KEY = 'harmony.tokens.v1'
const ACTIVE_KEY = 'harmony.active-profile.v1'

export interface StoredToken {
  token: string
}

export type TokenMap = Record<string, StoredToken>

export class ApiError extends Error {
  status: number
  detail: unknown

  constructor(status: number, detail: unknown) {
    super(typeof detail === 'string' ? detail : 'Request failed')
    this.status = status
    this.detail = detail
  }
}

export const authStore = {
  tokens(): TokenMap {
    try {
      return JSON.parse(localStorage.getItem(TOKENS_KEY) ?? '{}') as TokenMap
    } catch {
      return {}
    }
  },
  activeId(): number | null {
    const raw = localStorage.getItem(ACTIVE_KEY)
    return raw ? Number(raw) : null
  },
  setActive(id: number | null) {
    if (id === null) localStorage.removeItem(ACTIVE_KEY)
    else localStorage.setItem(ACTIVE_KEY, String(id))
  },
  setToken(profileId: number, entry: StoredToken) {
    const tokens = authStore.tokens()
    tokens[String(profileId)] = entry
    localStorage.setItem(TOKENS_KEY, JSON.stringify(tokens))
  },
  clearToken(profileId: number) {
    const tokens = authStore.tokens()
    delete tokens[String(profileId)]
    localStorage.setItem(TOKENS_KEY, JSON.stringify(tokens))
  },
  clearAll() {
    localStorage.removeItem(TOKENS_KEY)
    localStorage.removeItem(ACTIVE_KEY)
  },
}

export async function api<T>(
  path: string,
  options: { method?: string; body?: unknown; token?: string | null } = {},
): Promise<T> {
  const headers: Record<string, string> = { Accept: 'application/json' }
  if (options.body !== undefined) headers['Content-Type'] = 'application/json'
  if (options.token) headers.Authorization = `Bearer ${options.token}`

  const response = await fetch(`${API_BASE}/api${path}`, {
    method: options.method ?? 'GET',
    // The visitor cookie identifies which spaces belong to this browser.
    credentials: 'include',
    headers,
    body: options.body !== undefined ? JSON.stringify(options.body) : undefined,
  })

  if (response.status === 204) return undefined as T

  const text = await response.text()
  const data = text ? JSON.parse(text) : null
  if (!response.ok) {
    const detail = data?.detail ?? data ?? response.statusText
    if (response.status === 401) window.dispatchEvent(new Event('harmony:unauthorized'))
    if (response.status === 403 && isPrivateAccessRequired(detail)) {
      window.dispatchEvent(new Event('harmony:private-required'))
    }
    throw new ApiError(response.status, detail)
  }
  return data as T
}

export function isPrivateAccessRequired(detail: unknown): boolean {
  return Boolean(
    detail &&
      typeof detail === 'object' &&
      'code' in detail &&
      (detail as { code: unknown }).code === 'private_access_required',
  )
}

export function errorMessage(error: unknown): string {
  if (error instanceof ApiError) {
    if (typeof error.detail === 'string') return error.detail
    if (error.detail && typeof error.detail === 'object' && 'message' in error.detail) {
      return String((error.detail as { message: unknown }).message)
    }
  }
  if (error instanceof Error) return error.message
  return 'Something went wrong. Please try again.'
}
