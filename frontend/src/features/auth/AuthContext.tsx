import {
  useCallback,
  useEffect,
  useMemo,
  useState,
  type ReactNode,
} from 'react'

import { AuthContext } from './auth-context-internal'
import {
  getCurrentUser,
  login,
  logout,
  restoreSession,
  type LoginCredentials,
  type User,
} from './auth'

export function AuthProvider({ children }: { children: ReactNode }) {
  const [user, setUser] = useState<User | null>(null)
  const [loading, setLoading] = useState(true)

  useEffect(() => {
    let active = true

    async function initializeSession() {
      try {
        const restoredUser = await restoreSession()
        if (active) setUser(restoredUser)
      } finally {
        if (active) setLoading(false)
      }
    }

    void initializeSession()

    return () => {
      active = false
    }
  }, [])

  const signIn = useCallback(async (credentials: LoginCredentials) => {
    const authenticatedUser = await login(credentials)
    setUser(authenticatedUser)
    return authenticatedUser
  }, [])

  const signOut = useCallback(async () => {
    try {
      await logout()
    } finally {
      setUser(null)
    }
  }, [])

  const refreshUser = useCallback(async () => {
    const currentUser = await getCurrentUser()
    setUser(currentUser)
    return currentUser
  }, [])

  const value = useMemo(
    () => ({ user, loading, signIn, signOut, refreshUser }),
    [user, loading, signIn, signOut, refreshUser],
  )

  return (
    <AuthContext.Provider value={value}>
      {children}
    </AuthContext.Provider>
  )
}
