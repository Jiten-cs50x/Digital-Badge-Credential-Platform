import { Navigate, Outlet } from 'react-router-dom'
import { useAuth } from './useAuth'

export default function GuestRoute() {
  const { user, loading } = useAuth()

  if (loading) {
    return (
      <main className="auth-loading" aria-live="polite">
        <p>Loading your session...</p>
      </main>
    )
  }

  if (user) {
    return <Navigate to="/dashboard" replace />
  }

  return <Outlet />
}
