import { useState } from 'react'
import { Link } from 'react-router-dom'
import { useApi, useDocumentTitle, useLoader } from '../lib/hooks'
import { errorMessage } from '../lib/api'
import type { Room } from '../lib/types'
import { EmptyState, Icon, PageHeader, ProgressBadge, Spinner } from '../components/ui'

const TEMPLATES = [
  { id: 'custom', label: 'My own topic', title: '', description: '', icon: 'chat' },
  {
    id: 'general',
    label: 'General relationship',
    title: 'General relationship',
    description: 'Everyday life, feelings and how things are going.',
    icon: 'heart',
  },
  {
    id: 'communication',
    label: 'Communication',
    title: 'Communication',
    description: 'How we talk, listen and repair after disagreements.',
    icon: 'chat',
  },
  {
    id: 'plans',
    label: 'Future plans',
    title: 'Future plans',
    description: 'Marriage, children, money, home and career.',
    icon: 'compass',
  },
  {
    id: 'trust',
    label: 'Trust',
    title: 'Trust',
    description: 'Trust, honesty, jealousy and feeling understood.',
    icon: 'shield',
  },
]

export function Rooms() {
  useDocumentTitle('Rooms')
  const api = useApi()
  const rooms = useLoader(() => api<{ rooms: Room[] }>('/rooms'), [api])
  const [creating, setCreating] = useState(false)
  const [template, setTemplate] = useState('custom')
  const [title, setTitle] = useState('')
  const [description, setDescription] = useState('')
  const [icon, setIcon] = useState('chat')
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState<string | null>(null)

  const reset = () => {
    setTemplate('custom')
    setTitle('')
    setDescription('')
    setIcon('chat')
    setError(null)
  }

  const pickTemplate = (id: string) => {
    const choice = TEMPLATES.find((item) => item.id === id) ?? TEMPLATES[0]
    setTemplate(id)
    setTitle(choice.title)
    setDescription(choice.description)
    setIcon(choice.icon)
  }

  const submit = async (event: React.FormEvent) => {
    event.preventDefault()
    if (!title.trim()) {
      setError('Give the room a name.')
      return
    }
    setBusy(true)
    setError(null)
    try {
      await api('/rooms', { method: 'POST', body: { title, description, icon } })
      setCreating(false)
      reset()
      await rooms.reload()
    } catch (caught) {
      setError(errorMessage(caught))
    } finally {
      setBusy(false)
    }
  }

  return (
    <div className="fade-in">
      <PageHeader
        eyebrow="Spaces"
        title="Your rooms"
        description="A room keeps its own sessions, reports and agreements. Make as many or as few as you like."
        action={
          <button
            type="button"
            className="btn-primary"
            onClick={() => {
              setCreating((value) => !value)
              setError(null)
            }}
          >
            <Icon name="plus" className="h-4 w-4" />
            New room
          </button>
        }
      />

      {creating && (
        <form onSubmit={submit} className="card mb-6 p-6 rise-in">
          <h2 className="section-title">New room</h2>
          <p className="mt-1 text-sm text-ink-500">
            Start from an idea below, or write your own. Everything stays editable.
          </p>
          <div className="mt-4 flex flex-wrap gap-2">
            {TEMPLATES.map((choice) => (
              <button
                key={choice.id}
                type="button"
                onClick={() => pickTemplate(choice.id)}
                aria-pressed={template === choice.id}
                className={`rounded-full border px-4 py-1.5 text-sm transition ${
                  template === choice.id
                    ? 'border-mint-400 bg-mint-50 font-semibold text-mint-800'
                    : 'border-mint-100 text-ink-600 hover:border-mint-300'
                }`}
              >
                {choice.label}
              </button>
            ))}
          </div>
          <div className="mt-5 grid gap-4">
            <div>
              <label className="label" htmlFor="room-title">
                Room name
              </label>
              <input
                id="room-title"
                className="field"
                placeholder="e.g. Money and plans"
                value={title}
                onChange={(event) => setTitle(event.target.value)}
                maxLength={120}
                required
              />
            </div>
            <div>
              <label className="label" htmlFor="room-description">
                What is it for? <span className="font-normal text-ink-400">Optional</span>
              </label>
              <textarea
                id="room-description"
                className="field min-h-[72px] resize-y"
                placeholder="A short description you both understand."
                value={description}
                onChange={(event) => setDescription(event.target.value)}
                maxLength={2000}
              />
            </div>
          </div>
          {error && <p className="mt-3 text-sm text-red-600">{error}</p>}
          <div className="mt-5 flex gap-2">
            <button type="submit" className="btn-primary" disabled={busy}>
              {busy ? <Spinner /> : <Icon name="plus" className="h-4 w-4" />}
              Create room
            </button>
            <button
              type="button"
              className="btn-ghost"
              onClick={() => {
                setCreating(false)
                reset()
              }}
            >
              Cancel
            </button>
          </div>
        </form>
      )}

      {rooms.loading ? (
        <div className="flex h-56 items-center justify-center text-mint-600">
          <Spinner className="h-7 w-7" />
        </div>
      ) : rooms.data?.rooms.length ? (
        <div className="grid gap-4 sm:grid-cols-2 xl:grid-cols-3">
          {rooms.data.rooms.map((room) => (
            <Link
              key={room.id}
              to={`/rooms/${room.id}`}
              className="group flex flex-col rounded-3xl border border-mint-100 bg-white p-5 shadow-soft transition hover:-translate-y-0.5 hover:border-mint-300 hover:shadow-lift"
            >
              <div className="flex items-start justify-between">
                <span className="flex h-11 w-11 items-center justify-center rounded-2xl bg-mint-100 text-mint-700">
                  <Icon name={room.icon} className="h-5 w-5" />
                </span>
                {room.progress_indicator && <ProgressBadge indicator={room.progress_indicator} />}
              </div>
              <h3 className="mt-4 text-base font-semibold">{room.title}</h3>
              <p className="mt-1 line-clamp-2 flex-1 text-sm leading-relaxed text-ink-500">
                {room.description || 'No description yet.'}
              </p>
              <div className="mt-4 flex items-center justify-between border-t border-mint-50 pt-3 text-xs text-ink-400">
                <span>
                  {room.session_count ?? 0} session{room.session_count === 1 ? '' : 's'}
                </span>
                <span className="inline-flex items-center gap-1 font-semibold text-mint-700">
                  Open <Icon name="arrow" className="h-3.5 w-3.5" />
                </span>
              </div>
            </Link>
          ))}
        </div>
      ) : (
        <EmptyState
          icon="chat"
          title="No rooms yet"
          description="Make your first room to give a conversation a clear focus."
          action={
            <button type="button" className="btn-primary" onClick={() => setCreating(true)}>
              <Icon name="plus" className="h-4 w-4" /> New room
            </button>
          }
        />
      )}
    </div>
  )
}
