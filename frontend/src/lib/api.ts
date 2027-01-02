const API_BASE_URL = import.meta.env.VITE_API_BASE_URL

if (!API_BASE_URL) {
  throw new Error('VITE_API_BASE_URL is not configured.')
}

export class ApiError extends Error {
  status: number
  data: unknown

  constructor(message: string, status: number, data: unknown) {
    super(message)
    this.name = 'ApiError'
    this.status = status
    this.data = data
  }
}

export interface AuthTokens {
  access: string
  refresh: string
}

const TOKEN_KEY = 'dcp_auth_tokens'

export function getTokens(): AuthTokens | null {
  const stored = localStorage.getItem(TOKEN_KEY)
  if (!stored) return null

  try {
    const parsed: unknown = JSON.parse(stored)

    if (
      typeof parsed === 'object' &&
      parsed !== null &&
      'access' in parsed &&
      'refresh' in parsed &&
      typeof parsed.access === 'string' &&
      typeof parsed.refresh === 'string' &&
      parsed.access.length > 0 &&
      parsed.refresh.length > 0
    ) {
      return parsed as AuthTokens
    }
  } catch {
    // Invalid stored session.
  }

  clearTokens()
  return null
}

export function saveTokens(tokens: AuthTokens): void {
  localStorage.setItem(TOKEN_KEY, JSON.stringify(tokens))
}

export function clearTokens(): void {
  localStorage.removeItem(TOKEN_KEY)
}

function getErrorMessage(data: unknown): string {
  if (typeof data === 'string') return data

  if (data && typeof data === 'object') {
    const record = data as Record<string, unknown>

    if (typeof record.detail === 'string') return record.detail
    if (typeof record.message === 'string') return record.message

    const messages = Object.values(record).flatMap((value) => {
      if (typeof value === 'string') return [value]

      if (Array.isArray(value)) {
        return value.filter(
          (item): item is string => typeof item === 'string',
        )
      }

      return []
    })

    if (messages.length) return messages.join(' ')
  }

  return 'Something went wrong. Please try again.'
}

let refreshPromise: Promise<string | null> | null = null

async function refreshAccessToken(): Promise<string | null> {
  if (refreshPromise) return refreshPromise

  refreshPromise = (async () => {
    const tokens = getTokens()
    if (!tokens?.refresh) return null

    try {
      const response = await fetch(`${API_BASE_URL}/auth/token/refresh/`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ refresh: tokens.refresh }),
      })

      if (!response.ok) {
        clearTokens()
        return null
      }

      const data: unknown = await response.json()

      if (
        typeof data !== 'object' ||
        data === null ||
        !('access' in data) ||
        typeof data.access !== 'string' ||
        !data.access
      ) {
        clearTokens()
        return null
      }

      const updatedTokens: AuthTokens = {
        access: data.access,
        refresh:
          'refresh' in data &&
          typeof data.refresh === 'string' &&
          data.refresh
            ? data.refresh
            : tokens.refresh,
      }

      saveTokens(updatedTokens)
      return updatedTokens.access
    } catch {
      return null
    }
  })()

  try {
    return await refreshPromise
  } finally {
    refreshPromise = null
  }
}

interface RequestOptions extends RequestInit {
  auth?: boolean
  retryOnUnauthorized?: boolean
}

async function parseResponse<T>(response: Response): Promise<T> {
  if (response.status === 204) return undefined as T

  const contentType = response.headers.get('content-type') ?? ''

  if (contentType.includes('application/json')) {
    return (await response.json()) as T
  }

  return (await response.blob()) as T
}

async function handleError(response: Response): Promise<never> {
  const data = await response.json().catch(() => null)

  throw new ApiError(
    getErrorMessage(data),
    response.status,
    data,
  )
}

export async function apiRequest<T>(
  path: string,
  options: RequestOptions = {},
): Promise<T> {
  const {
    auth = true,
    retryOnUnauthorized = true,
    headers: suppliedHeaders,
    ...requestOptions
  } = options

  const headers = new Headers(suppliedHeaders)

  if (
    requestOptions.body &&
    !(requestOptions.body instanceof FormData) &&
    !headers.has('Content-Type')
  ) {
    headers.set('Content-Type', 'application/json')
  }

  const tokens = getTokens()

  if (auth && tokens?.access) {
    headers.set('Authorization', `Bearer ${tokens.access}`)
  }

  const url = `${API_BASE_URL}${path}`

  const response = await fetch(url, {
    ...requestOptions,
    headers,
  })

  if (response.status === 401 && auth && retryOnUnauthorized) {
    const newAccess = await refreshAccessToken()

    if (newAccess) {
      headers.set('Authorization', `Bearer ${newAccess}`)

      const retryResponse = await fetch(url, {
        ...requestOptions,
        headers,
      })

      if (!retryResponse.ok) {
        return handleError(retryResponse)
      }

      return parseResponse<T>(retryResponse)
    }

    clearTokens()
  }

  if (!response.ok) {
    return handleError(response)
  }

  return parseResponse<T>(response)
}
