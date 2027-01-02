import { Navigate, Outlet, useLocation } from 'react-router-dom'
import type { UserRole } from './auth'
import { useAuth } from './useAuth'

interface ProtectedRouteProps {
  allowedRoles?: UserRole[]
}

export default function ProtectedRoute({
  allowedRoles,
}: ProtectedRouteProps) {
  const { user, loading } = useAuth()
  const location = useLocation()

  if (loading) {
    return (
      <main className="auth-loading" aria-live="polite">
        <p>Loading your session...</p>
      </main>
    )
  }

  if (!user) {
    return <Navigate to="/login" replace state={{ from: location }} />
  }

  if (allowedRoles && !allowedRoles.includes(user.role)) {
    return (
      <main className="auth-loading">
        <h1>Access denied</h1>
        <p>Your account does not have permission to access this page.</p>
      </main>
    )
  }

  return <Outlet />
}
