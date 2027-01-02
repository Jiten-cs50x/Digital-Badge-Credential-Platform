import { apiRequest } from '../../lib/api'

export interface RegistrationAttendance {
  id: string
  status: string
  notes: string
  marked_by_email: string
  marked_at: string
}

export interface RegistrationRecord {
  id: string
  event_title: string
  event_slug: string
  student_email: string
  answers: Record<string, unknown>
  status: string
  submitted_at: string
  reviewed_at: string | null
  review_notes: string
  attendance: RegistrationAttendance | null
}

export interface PaginatedRegistrations {
  count: number
  next: string | null
  previous: string | null
  results: RegistrationRecord[]
}

export function getMyRegistrations(page: number, pageSize = 12) {
  const params = new URLSearchParams({
    page: String(page),
    page_size: String(pageSize),
  })

  return apiRequest<PaginatedRegistrations>(
    `/registrations/me/?${params.toString()}`,
  )
}
