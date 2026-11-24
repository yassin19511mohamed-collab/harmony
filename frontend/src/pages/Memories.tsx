import { useState } from 'react'
import { useApp } from '../context/AppContext'
import { errorMessage } from '../lib/api'
import { useApi, useDocumentTitle, useLoader } from '../lib/hooks'
import type { Memory, Room } from '../lib/types'
import { Badge, EmptyState, Icon, PageHeader, Spinner } from '../components/ui'

interface Suggestion {
  content: string
  scope: string
  reason: string
  room_id: number
  report_id: number
}

export function Memories() {
  useDocumentTitle('Memories')
  const api = useApi()
  const { partner } = useApp()
  const memories = useLoader(() => api<{ memories: Memory[] }>('/memories'), [api])
  const suggestions = useLoader(
    () => api<{ suggestions: Suggestion[] }>('/memories/suggestions'),
    [api],
  )
  const rooms = useLoader(() => api<{ rooms: Room[] }>('/rooms'), [api])

  const [filter, setFilter] = useState<'all' | 'private' | 'shared'>('all')
  const [content, setContent] = useState('')
  const [roomId, setRoomId] = useState('')
  const [scope, setScope] = useState<'private' | 'shared'>('private')
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState<string | null>(null)
  const [editing, setEditing] = useState<number | null>(null)
  const [editText, setEditText] = useState('')

  const reloadAll = async () => {
    await Promise.all([memories.reload(), suggestions.reload()])
  }

  const create = async (event: React.FormEvent) => {
    event.preventDefault()
    if (!content.trim()) return
    setBusy(true)
    setError(null)
    try {
      await api('/memories', {
        method: 'POST',
        body: {
          content,
          scope,
          room_id: roomId ? Number(roomId) : null,
        },
      })
      setContent('')
      await reloadAll()
    } catch (caught) {
      setError(errorMessage(caught))
    } finally {
      setBusy(false)
    }
  }

  const saveSuggestion = async (suggestion: Suggestion) => {
    setBusy(true)
    setError(null)
    try {
      await api('/memories', {
        method: 'POST',
        body: {
          content: suggestion.content,
          scope: 'shared',
          room_id: suggestion.room_id,
        },
      })
      await reloadAll()
    } catch (caught) {
      setError(errorMessage(caught))
    } finally {
      setBusy(false)
    }
  }

  const approve = async (memory: Memory) => {
    setBusy(true)
    setError(null)
    try {
      await api(`/memories/${memory.id}/approve`, { method: 'POST' })
      await reloadAll()
    } catch (caught) {
      setError(errorMessage(caught))
    } finally {
      setBusy(false)
    }
  }

  const saveEdit = async (memory: Memory) => {
    setBusy(true)
    try {
      await api(`/memories/${memory.id}`, { method: 'PATCH', body: { content: editText } })
      setEditing(null)
      await memories.reload()
    } catch (caught) {
      setError(errorMessage(caught))
    } finally {
      setBusy(false)
    }
  }

  const remove = async (memory: Memory) => {
    if (!window.confirm('Delete this memory permanently?')) return
    setBusy(true)
    try {
      await api(`/memories/${memory.id}`, { method: 'DELETE' })
      await reloadAll()
    } catch (caught) {
      setError(errorMessage(caught))
    } finally {
      setBusy(false)
    }
  }

  const roomName = (id: number | null) =>
    id ? rooms.data?.rooms.find((room) => room.id === id)?.title ?? 'Room' : 'General'

  const visible = (memories.data?.memories ?? []).filter((memory) =>
    filter === 'all' ? true : memory.scope === filter,
  )
  const partnerName = partner?.display_name ?? 'your partner'

  return (
    <div className="fade-in">
      <PageHeader
        eyebrow="Continuity"
        title="Memories"
        description="Private notes are yours alone. A shared memory is visible to both of you, but it only reaches your reports and sessions once you both approve it."
      />

      <div className="grid gap-6 lg:grid-cols-[minmax(0,1fr)_minmax(0,1.4fr)]">
        <div className="space-y-4">
          <form onSubmit={create} className="card p-5">
            <h2 className="section-title">Save something</h2>
            <p className="mt-1 text-xs text-ink-400">
              A goal, an agreement, or something you want to remember.
            </p>
            <textarea
              className="field mt-3 min-h-[100px] resize-y"
              placeholder="e.g. We agreed to a 10-minute check-in after dinner."
              value={content}
              onChange={(event) => setContent(event.target.value)}
              maxLength={4000}
            />
            <div className="mt-3 grid gap-2 sm:grid-cols-2">
              <div>
                <label className="label" htmlFor="memory-room">
                  Room
                </label>
                <select
                  id="memory-room"
                  className="field"
                  value={roomId}
                  onChange={(event) => setRoomId(event.target.value)}
                >
                  <option value="">General</option>
                  {rooms.data?.rooms.map((room) => (
                    <option key={room.id} value={room.id}>
                      {room.title}
                    </option>
                  ))}
                </select>
              </div>
              <div>
                <label className="label" htmlFor="memory-scope">
                  Visibility
                </label>
                <select
                  id="memory-scope"
                  className="field"
                  value={scope}
                  onChange={(event) => setScope(event.target.value as 'private' | 'shared')}
                >
                  <option value="private">Private to me</option>
                  <option value="shared">Shared (needs approval)</option>
                </select>
              </div>
            </div>
            {error && <p className="mt-3 text-sm text-red-600">{error}</p>}
            <button type="submit" className="btn-primary mt-4 w-full" disabled={busy || !content.trim()}>
              {busy ? <Spinner /> : <Icon name="plus" className="h-4 w-4" />}
              Save memory
            </button>
          </form>

          {suggestions.data?.suggestions.length ? (
            <section className="card-mint p-5">
              <h2 className="section-title">Suggested by Harmony</h2>
              <p className="mt-1 text-xs text-ink-500">
                Nothing is saved until you choose. Shared suggestions still need your partner's
                approval.
              </p>
              <ul className="mt-3 space-y-3">
                {suggestions.data.suggestions.map((suggestion, index) => (
                  <li key={index} className="rounded-2xl border border-mint-200 bg-white p-4">
                    <p className="text-sm leading-relaxed text-ink-700">{suggestion.content}</p>
                    <p className="mt-1 text-xs text-ink-400">{suggestion.reason}</p>
                    <button
                      type="button"
                      className="btn-secondary mt-3 text-xs"
                      onClick={() => saveSuggestion(suggestion)}
                      disabled={busy}
                    >
                      Save as shared memory
                    </button>
                  </li>
                ))}
              </ul>
            </section>
          ) : null}
        </div>

        <div>
          <div className="mb-4 flex gap-1.5 rounded-full border border-mint-100 bg-white p-1">
            {(['all', 'private', 'shared'] as const).map((option) => (
              <button
                key={option}
                type="button"
                onClick={() => setFilter(option)}
                className={`flex-1 rounded-full px-3 py-1.5 text-xs font-semibold capitalize transition ${
                  filter === option ? 'bg-mint-600 text-white' : 'text-ink-500 hover:bg-mint-50'
                }`}
              >
                {option}
              </button>
            ))}
          </div>

          {memories.loading ? (
            <div className="flex h-48 items-center justify-center text-mint-600">
              <Spinner className="h-6 w-6" />
            </div>
          ) : visible.length ? (
            <ul className="space-y-3">
              {visible.map((memory) => (
                <li key={memory.id} className="card p-5">
                  <div className="flex flex-wrap items-center gap-2">
                    <Badge tone={memory.scope === 'shared' ? 'mint' : 'neutral'}>
                      {memory.scope === 'shared' ? 'Shared' : 'Private'}
                    </Badge>
                    {memory.awaiting_my_approval && (
                      <Badge tone="amber">Awaiting your approval</Badge>
                    )}
                    {memory.scope === 'shared' &&
                      memory.status === 'suggested' &&
                      !memory.awaiting_my_approval && (
                        <Badge tone="amber">Waiting for {partnerName}</Badge>
                      )}
                    <span className="text-xs text-ink-400">{roomName(memory.room_id)}</span>
                    <span className="ml-auto text-[11px] text-ink-300">
                      {new Date(memory.created_at).toLocaleDateString()}
                    </span>
                  </div>

                  {editing === memory.id ? (
                    <div className="mt-3">
                      <textarea
                        className="field min-h-[80px] resize-y"
                        value={editText}
                        onChange={(event) => setEditText(event.target.value)}
                      />
                      <div className="mt-2 flex gap-2">
                        <button
                          type="button"
                          className="btn-primary text-xs"
                          onClick={() => saveEdit(memory)}
                          disabled={busy}
                        >
                          Save
                        </button>
                        <button type="button" className="btn-ghost text-xs" onClick={() => setEditing(null)}>
                          Cancel
                        </button>
                      </div>
                    </div>
                  ) : (
                    <p className="mt-2 text-sm leading-relaxed text-ink-700">{memory.content}</p>
                  )}

                  <div className="mt-3 flex flex-wrap items-center gap-2 border-t border-mint-50 pt-3">
                    {memory.awaiting_my_approval && (
                      <button
                        type="button"
                        className="btn-primary text-xs"
                        onClick={() => approve(memory)}
                        disabled={busy}
                      >
                        <Icon name="check" className="h-3.5 w-3.5" /> Approve sharing
                      </button>
                    )}
                    {memory.is_mine && editing !== memory.id && (
                      <>
                        <button
                          type="button"
                          className="btn-ghost text-xs"
                          onClick={() => {
                            setEditing(memory.id)
                            setEditText(memory.content)
                          }}
                        >
                          <Icon name="edit" className="h-3.5 w-3.5" /> Edit
                        </button>
                        <button
                          type="button"
                          className="btn-ghost text-xs text-red-600 hover:bg-red-50"
                          onClick={() => remove(memory)}
                          disabled={busy}
                        >
                          <Icon name="trash" className="h-3.5 w-3.5" /> Delete
                        </button>
                      </>
                    )}
                    {memory.scope === 'shared' && (
                      <span className="ml-auto text-[11px] text-ink-400">
                        {memory.approvals.length} of 2 approvals
                      </span>
                    )}
                  </div>
                </li>
              ))}
            </ul>
          ) : (
            <EmptyState
              icon="leaf"
              title="Nothing saved here"
              description={
                filter === 'private'
                  ? 'Your private notes will appear here. Only you can see them.'
                  : 'Save a goal or agreement to keep it available in this room.'
              }
            />
          )}
        </div>
      </div>
    </div>
  )
}
