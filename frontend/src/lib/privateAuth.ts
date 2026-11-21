/**
 * Private-access tokens live in memory only.
 *
 * They are never written to localStorage or sessionStorage, so a reload or a
 * profile switch drops them. Ordinary profile tokens stay in localStorage
 * because they only unlock non-private screens.
 */
const tokens = new Map<number, string>()

export const privateAuth = {
  get(profileId: number): string | null {
    return tokens.get(profileId) ?? null
  },
  set(profileId: number, token: string): void {
    tokens.set(profileId, token)
  },
  clear(profileId: number): void {
    tokens.delete(profileId)
  },
  clearAll(): void {
    tokens.clear()
  },
  size(): number {
    return tokens.size
  },
}
