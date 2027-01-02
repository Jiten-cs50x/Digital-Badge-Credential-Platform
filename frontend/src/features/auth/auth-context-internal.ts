import { createContext } from 'react'
import type { LoginCredentials, User } from './auth'

export interface AuthContextValue {
  user: User | null
  loading: boolean
  signIn: (credentials: LoginCredentials) => Promise<User>
  signOut: () => Promise<void>
  refreshUser: () => Promise<User>
}

export const AuthContext = createContext<AuthContextValue | undefined>(undefined)
