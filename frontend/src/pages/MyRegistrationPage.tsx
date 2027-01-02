import { useEffect, useState } from 'react'
import {
  getMyRegistrations,
  type RegistrationRecord,
} from '../features/dashboard/registrations'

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

function getStatusClass(status: string): string {
  switch (status) {
    case 'APPROVED':
      return 'registration-status registration-status-approved'
    case 'REJECTED':
    case 'CANCELLED':
    case 'REPLACED':
      return 'registration-status registration-status-negative'
    case 'WAITLISTED':
      return 'registration-status registration-status-waitlisted'
    default:
      return 'registration-status registration-status-pending'
  }
}

interface RegistrationCardProps {
  registration: RegistrationRecord
}

function RegistrationCard({ registration }: RegistrationCardProps) {
  return (
    <article className="my-registration-card">
      <div className="my-registration-card-heading">
        <div>
          <p className="my-registration-reference">
            REGISTRATION · {registration.id.slice(0, 8).toUpperCase()}
          </p>
          <h2>{registration.event_title}</h2>
        </div>

        <span className={getStatusClass(registration.status)}>
          {formatStatus(registration.status)}
        </span>
      </div>

      <dl className="my-registration-details">
        <div>
          <dt>SUBMITTED</dt>
          <dd>{formatDate(registration.submitted_at, true)}</dd>
        </div>

        <div>
          <dt>STUDENT ACCOUNT</dt>
          <dd>{registration.student_email}</dd>
        </div>

        <div>
          <dt>REVIEWED</dt>
          <dd>
            {registration.reviewed_at
              ? formatDate(registration.reviewed_at, true)
              : 'Awaiting review'}
          </dd>
        </div>
      </dl>

      {registration.review_notes && (
        <div className="my-registration-notes">
          <h3>Review notes</h3>
          <p>{registration.review_notes}</p>
        </div>
      )}

      {registration.attendance && (
        <div className="my-registration-attendance">
          <div>
            <h3>Attendance</h3>
            <p>
              {formatStatus(registration.attendance.status)}
            </p>
          </div>

          <p className="my-registration-attendance-date">
            Marked {formatDate(registration.attendance.marked_at, true)}
          </p>

          {registration.attendance.notes && (
            <p className="my-registration-attendance-notes">
              {registration.attendance.notes}
            </p>
          )}
        </div>
      )}
    </article>
  )
}

export default function MyRegistrationPage() {
  const [registrations, setRegistrations] = useState<RegistrationRecord[]>([])
  const [count, setCount] = useState(0)
  const [page, setPage] = useState(1)
  const [hasNext, setHasNext] = useState(false)
  const [hasPrevious, setHasPrevious] = useState(false)
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState<string | null>(null)
  const [reloadKey, setReloadKey] = useState(0)

  useEffect(() => {
    let active = true

    async function loadRegistrations() {
      setLoading(true)
      setError(null)

      try {
        const response = await getMyRegistrations(page, PAGE_SIZE)

        if (!active) return

        setRegistrations(response.results)
        setCount(response.count)
        setHasNext(Boolean(response.next))
        setHasPrevious(Boolean(response.previous))
      } catch (cause) {
        if (!active) return

        setRegistrations([])
        setCount(0)
        setHasNext(false)
        setHasPrevious(false)
        setError(
          cause instanceof Error
            ? cause.message
            : 'Unable to load your registrations. Please try again.',
        )
      } finally {
        if (active) setLoading(false)
      }
    }

    void loadRegistrations()

    return () => {
      active = false
    }
  }, [page, reloadKey])

  const totalPages = Math.max(1, Math.ceil(count / PAGE_SIZE))

  return (
    <>
      <section className="events-page-heading">
        <div>
          <p className="dashboard-page-eyebrow">YOUR EVENT ACTIVITY</p>
          <h1 className="dashboard-page-title">My Registration</h1>
          <p className="dashboard-page-description">
            Track your event registrations, review decisions and attendance
            updates in one place.
          </p>
        </div>

        {!loading && !error && (
          <p className="events-result-count">
            {count} {count === 1 ? 'registration' : 'registrations'}
          </p>
        )}
      </section>

      {loading && (
        <div className="events-feedback" role="status" aria-live="polite">
          Loading your registrations…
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

      {!loading && !error && registrations.length === 0 && (
        <div className="events-feedback">
          <h2>No registrations yet</h2>
          <p>
            When you register for an event, its status and updates will appear
            here.
          </p>
        </div>
      )}

      {!loading && !error && registrations.length > 0 && (
        <>
          <div className="my-registration-list">
            {registrations.map((registration) => (
              <RegistrationCard
                key={registration.id}
                registration={registration}
              />
            ))}
          </div>

          {totalPages > 1 && (
            <nav
              className="events-pagination"
              aria-label="Registration pages"
            >
              <button
                type="button"
                disabled={!hasPrevious || loading}
                onClick={() => setPage((current) => current - 1)}
              >
                Previous
              </button>

              <span>
                Page {page} of {totalPages}
              </span>

              <button
                type="button"
                disabled={!hasNext || loading}
                onClick={() => setPage((current) => current + 1)}
              >
                Next
              </button>
            </nav>
          )}
        </>
      )}
    </>
  )
}
