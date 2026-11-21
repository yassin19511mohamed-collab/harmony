import { useCallback, useEffect, useState, type DependencyList } from 'react'
import { api, errorMessage } from './api'
import { useApp } from '../context/AppContext'

export function useApi() {
  // apiToken is the private-scope token when the profile is unlocked, otherwise
  // the ordinary one. Private endpoints only accept the former.
  const { apiToken } = useApp()
  return useCallback(
    <T,>(path: string, options: { method?: string; body?: unknown } = {}) =>
      api<T>(path, { ...options, token: apiToken }),
    [apiToken],
  )
}

export function useLoader<T>(load: () => Promise<T>, deps: DependencyList) {
  const [data, setData] = useState<T | null>(null)
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState<string | null>(null)

  const reload = useCallback(async () => {
    setLoading(true)
    try {
      const result = await load()
      setData(result)
      setError(null)
      return result
    } catch (caught) {
      setError(errorMessage(caught))
      return null
    } finally {
      setLoading(false)
    }
  }, deps)

  useEffect(() => {
    void reload()
  }, [reload])

  return { data, loading, error, reload, setData }
}

export function useDocumentTitle(title: string) {
  useEffect(() => {
    document.title = `${title} · Harmony`
  }, [title])
}
