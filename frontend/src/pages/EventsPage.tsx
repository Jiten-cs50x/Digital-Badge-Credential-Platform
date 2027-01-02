import { useEffect, useState } from 'react'
import { useAuth } from '../features/auth/useAuth'
import {
  getEvents,
  registerForEvent,
  type EventRecord,
} from '../features/dashboard/events'

const PAGE_SIZE = 12

function formatDate(value: string, includeTime = false): string {
  const date = new Date(value)

  if (Number.isNaN(date.getTime())) return 'Date unavailable'

  return new Intl.DateTimeFormat('en-IN', {
    day: 'numeric',
    month: 'short',
    year: 'numeric',
    ...(includeTime ? { hour: 'numeric', minute: '2-digit' } : {}),
  }).format(date)
}

function formatStatus(status: string): string {
  return status
    .replaceAll('_', ' ')
    .toLowerCase()
    .replace(/\b\w/g, (letter) => letter.toUpperCase())
}

function getRegistrationState(event: EventRecord): string {
  const now = Date.now()
  const opens = new Date(event.registration_opens_at).getTime()
  const closes = new Date(event.registration_closes_at).getTime()

  if (event.status !== 'PUBLISHED') return 'Unavailable'
  if (now < opens) return 'Registration opens soon'
  if (now > closes) return 'Registration closed'

  return 'Registration open'
}

interface EventCardProps {
  event: EventRecord
  isStudent: boolean
  registrationStatus?: string
  registering: boolean
  registrationError?: string
  onRegister: (event: EventRecord) => void
}

function EventCard({
  event,
  isStudent,
  registrationStatus,
  registering,
  registrationError,
  onRegister,
}: EventCardProps) {
  const startDate = formatDate(event.starts_at)
  const endDate = formatDate(event.ends_at)
  const registrationState = getRegistrationState(event)

  const canRegister =
    isStudent &&
    registrationState === 'Registration open' &&
    !registrationStatus

  return (
    <article className="event-card">
      <div className="event-card-topline">
        <span className="event-status">{formatStatus(event.status)}</span>
        {event.team_registration_enabled && (
          <span className="event-team-label">Team event</span>
        )}
      </div>

      <h2 className="event-card-title">{event.title}</h2>
      <p className="event-card-description">{event.description}</p>

      <dl className="event-card-details">
        <div>
          <dt>WHEN</dt>
          <dd>
            {startDate}
            {startDate !== endDate && <> – {endDate}</>}
          </dd>
        </div>

        <div>
          <dt>VENUE</dt>
          <dd>{event.venue || 'Venue not specified'}</dd>
        </div>

        <div>
          <dt>REGISTRATION CLOSES</dt>
          <dd>{formatDate(event.registration_closes_at, true)}</dd>
        </div>

        <div>
          <dt>CAPACITY</dt>
          <dd>{event.capacity === null ? 'Unlimited' : event.capacity}</dd>
        </div>
      </dl>

      {isStudent && (
        <div className="event-registration">
          {registrationStatus ? (
            <p className="event-registration-success" role="status">
              Registration submitted · {formatStatus(registrationStatus)}
            </p>
          ) : (
            <>
              <p className="event-registration-state">
                {registrationState}
              </p>

              {event.team_registration_enabled && (
                <p className="event-team-note">
                  This action registers you individually. Team creation and
                  invitations are handled separately.
                </p>
              )}

              <button
                type="button"
                className="event-register-button"
                disabled={!canRegister || registering}
                onClick={() => onRegister(event)}
              >
                {registering
                  ? 'Submitting…'
                  : registrationState === 'Registration open'
                    ? 'Register individually'
                    : registrationState}
              </button>
            </>
          )}

          {registrationError && (
            <p className="event-registration-error" role="alert">
              {registrationError}
            </p>
          )}
        </div>
      )}
    </article>
  )
}

export default function EventsPage() {
  const { user } = useAuth()

  const [events, setEvents] = useState<EventRecord[]>([])
  const [count, setCount] = useState(0)
  const [page, setPage] = useState(1)
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState<string | null>(null)
  const [reloadKey, setReloadKey] = useState(0)

  const [registeringId, setRegisteringId] = useState<string | null>(null)
  const [registrations, setRegistrations] = useState<Record<string, string>>({})
  const [registrationErrors, setRegistrationErrors] = useState<
    Record<string, string>
  >({})

  const isStudent = user?.role === 'STUDENT'

  useEffect(() => {
    let active = true

    async function loadEvents() {
      setLoading(true)
      setError(null)

      try {
        const response = await getEvents(page, PAGE_SIZE)

        if (!active) return

        setEvents(response.results)
        setCount(response.count)
      } catch (cause) {
        if (!active) return

        setEvents([])
        setCount(0)
        setError(
          cause instanceof Error
            ? cause.message
            : 'Unable to load events. Please try again.',
        )
      } finally {
        if (active) setLoading(false)
      }
    }

    void loadEvents()

    return () => {
      active = false
    }
  }, [page, reloadKey])

  async function handleRegister(event: EventRecord) {
    if (!isStudent || registeringId) return

    setRegisteringId(event.id)
    setRegistrationErrors((current) => {
      const next = { ...current }
      delete next[event.id]
      return next
    })

    try {
      const registration = await registerForEvent(event.slug)

      setRegistrations((current) => ({
        ...current,
        [event.id]: registration.status,
      }))
    } catch (cause) {
      setRegistrationErrors((current) => ({
        ...current,
        [event.id]:
          cause instanceof Error
            ? cause.message
            : 'Registration failed. Please try again.',
      }))
    } finally {
      setRegisteringId(null)
    }
  }

  const totalPages = Math.max(1, Math.ceil(count / PAGE_SIZE))

  return (
    <>
      <section className="events-page-heading">
        <div>
          <p className="dashboard-page-eyebrow">DISCOVER AND PARTICIPATE</p>
          <h1 className="dashboard-page-title">Events</h1>
          <p className="dashboard-page-description">
            Explore events available through your institution and keep track
            of important dates and registration windows.
          </p>
        </div>

        {!loading && !error && (
          <p className="events-result-count">
            {count} {count === 1 ? 'event' : 'events'}
          </p>
        )}
      </section>

      {loading && (
        <div className="events-feedback" role="status" aria-live="polite">
          Loading events…
        </div>
      )}

      {!loading && error && (
        <div className="events-feedback events-feedback-error" role="alert">
          <p>{error}</p>
          <button
            type="button"
            className="events-retry-button"
            onClick={() => setReloadKey((key) => key + 1)}
          >
            Try again
          </button>
        </div>
      )}

      {!loading && !error && events.length === 0 && (
        <div className="events-feedback">
          <h2>No events available</h2>
          <p>There are no events to display at the moment.</p>
        </div>
      )}

      {!loading && !error && events.length > 0 && (
        <>
          <section className="events-grid" aria-label="Events">
            {events.map((event) => (
              <EventCard
                key={event.id}
                event={event}
                isStudent={isStudent}
                registrationStatus={registrations[event.id]}
                registering={registeringId === event.id}
                registrationError={registrationErrors[event.id]}
                onRegister={handleRegister}
              />
            ))}
          </section>

          {totalPages > 1 && (
            <nav className="events-pagination" aria-label="Event pages">
              <button
                type="button"
                disabled={page <= 1}
                onClick={() => setPage((current) => current - 1)}
              >
                ← Previous
              </button>

              <span>
                Page {page} of {totalPages}
              </span>

              <button
                type="button"
                disabled={page >= totalPages}
                onClick={() => setPage((current) => current + 1)}
              >
                Next →
              </button>
            </nav>
          )}
        </>
      )}
    </>
  )
}
