import {
  apiRequest,
  clearTokens,
  getTokens,
  saveTokens,
  type AuthTokens,
} from '../../lib/api'

export type UserRole =
  | 'STUDENT'
  | 'ADMIN'
  | 'SUPER_ADMIN'
  | 'ACCOUNTS'

export interface User {
  id: number
  email: string
  first_name: string
  last_name: string
  role: UserRole
}

export interface LoginCredentials {
  email: string
  password: string
}

export interface RegistrationDetails {
  email: string
  password: string
  first_name: string
  last_name: string
}

export interface MessageResponse {
  detail: string
}

export interface RegistrationResponse {
  detail: string
  email: string
}

export async function login(
  credentials: LoginCredentials,
): Promise<User> {
  const tokens = await apiRequest<AuthTokens>('/auth/login/', {
    method: 'POST',
    auth: false,
    body: JSON.stringify(credentials),
  })

  if (!tokens?.access || !tokens?.refresh) {
    throw new Error('The login response did not contain valid tokens.')
  }

  saveTokens(tokens)

  try {
    return await getCurrentUser()
  } catch (error) {
    clearTokens()
    throw error
  }
}

export function register(
  details: RegistrationDetails,
): Promise<RegistrationResponse> {
  return apiRequest<RegistrationResponse>('/auth/register/', {
    method: 'POST',
    auth: false,
    body: JSON.stringify(details),
  })
}

export function getCurrentUser(): Promise<User> {
  return apiRequest<User>('/auth/me/')
}

export async function restoreSession(): Promise<User | null> {
  if (!getTokens()) return null

  try {
    return await getCurrentUser()
  } catch {
    clearTokens()
    return null
  }
}

export async function logout(): Promise<void> {
  const tokens = getTokens()

  try {
    if (tokens?.refresh) {
      await apiRequest<MessageResponse>('/auth/logout/', {
        method: 'POST',
        body: JSON.stringify({ refresh: tokens.refresh }),
        retryOnUnauthorized: false,
      })
    }
  } finally {
    clearTokens()
  }
}

export function verifyEmail(token: string): Promise<MessageResponse> {
  return apiRequest('/auth/verify-email/', {
    method: 'POST',
    auth: false,
    body: JSON.stringify({ token }),
  })
}

export function resendVerification(
  email: string,
): Promise<MessageResponse> {
  return apiRequest('/auth/resend-verification/', {
    method: 'POST',
    auth: false,
    body: JSON.stringify({ email }),
  })
}

export function requestPasswordReset(
  email: string,
): Promise<MessageResponse> {
  return apiRequest('/auth/password-reset/', {
    method: 'POST',
    auth: false,
    body: JSON.stringify({ email }),
  })
}

export function confirmPasswordReset(
  uid: string,
  token: string,
  newPassword: string,
): Promise<MessageResponse> {
  return apiRequest('/auth/password-reset/confirm/', {
    method: 'POST',
    auth: false,
    body: JSON.stringify({
      uid,
      token,
      new_password: newPassword,
    }),
  })
}
