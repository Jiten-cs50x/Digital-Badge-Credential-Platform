import { apiRequest } from '../../lib/api'

export interface EventRecord {
  id: string
  title: string
  slug: string
  description: string
  venue: string
  starts_at: string
  ends_at: string
  registration_opens_at: string
  registration_closes_at: string
  capacity: number | null
  team_registration_enabled: boolean
  min_team_size: number
  max_team_size: number
  status: string
  created_by: number
  created_by_email: string
  created_at: string
  updated_at: string
}

export interface PaginatedEvents {
  count: number
  next: string | null
  previous: string | null
  results: EventRecord[]
}

export function getEvents(page: number, pageSize = 12) {
  const params = new URLSearchParams({
    page: String(page),
    page_size: String(pageSize),
  })

  return apiRequest<PaginatedEvents>(`/events/?${params.toString()}`)
}

export interface EventRegistration {
  id: string
  event_title: string
  event_slug: string
  student_email: string
  answers: Record<string, unknown>
  status: string
  submitted_at: string
  reviewed_at: string | null
  review_notes: string
  attendance: {
    id: string
    status: string
    notes: string
    marked_by_email: string
    marked_at: string
  } | null
}

export function registerForEvent(slug: string) {
  return apiRequest<EventRegistration>(
    `/events/${encodeURIComponent(slug)}/register/`,
    {
      method: 'POST',
      body: JSON.stringify({ answers: {} }),
    },
  )
}
