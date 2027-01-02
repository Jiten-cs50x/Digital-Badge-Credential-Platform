import { BrowserRouter, Link, Navigate, Route, Routes } from 'react-router-dom'
import HomePage from './pages/HomePage'
import LoginPage from './pages/LoginPage'
import RegisterPage from './pages/RegisterPage'
import VerifyEmailPage from './pages/VerifyEmailPage'
import DashboardPage from './pages/DashboardPage'
import EventsPage from './pages/EventsPage'
import MyRegistrationPage from './pages/MyRegistrationPage'
import { AuthProvider } from './features/auth/AuthContext'
import GuestRoute from './features/auth/GuestRoute'
import ProtectedRoute from './features/auth/ProtectedRoute'
import DashboardLayout from './features/dashboard/DashboardLayout'

function NotFoundPage() {
  return (
    <main className="auth-loading">
      <h1>Page not found</h1>
      <Link to="/">Return to homepage</Link>
    </main>
  )
}

function UnimplementedPage() {
  return (
    <section>
      <p className="dashboard-page-eyebrow">WORKSPACE</p>
      <h1 className="dashboard-page-title">Coming next.</h1>
      <p className="dashboard-page-description">
        This section has not been connected to the backend yet. No sample
        records or placeholder data are displayed.
      </p>
      <div className="dashboard-welcome-rule" />
      <Link to="/dashboard">← Return to overview</Link>
    </section>
  )
}

function App() {
  return (
    <BrowserRouter>
      <AuthProvider>
        <Routes>
          <Route path="/" element={<HomePage />} />

          <Route element={<GuestRoute />}>
            <Route path="/login" element={<LoginPage />} />
            <Route path="/register" element={<RegisterPage />} />
          </Route>

          <Route path="/verify-email" element={<VerifyEmailPage />} />

          <Route element={<ProtectedRoute />}>
            <Route path="/dashboard" element={<DashboardLayout />}>
              <Route index element={<DashboardPage />} />
              <Route path="events" element={<EventsPage />} />
              <Route path="registration" element={<MyRegistrationPage />} />
              <Route path="payments" element={<UnimplementedPage />} />
              <Route path="payment-review" element={<UnimplementedPage />} />
              <Route path="registrations" element={<UnimplementedPage />} />
              <Route path="credentials" element={<UnimplementedPage />} />
              <Route path="users" element={<UnimplementedPage />} />
            </Route>

            <Route
              path="/forgot-password"
              element={<Navigate to="/login" replace />}
            />
            <Route
              path="/reset-password"
              element={<Navigate to="/login" replace />}
            />
            <Route path="/verify" element={<UnimplementedPage />} />
          </Route>

          <Route path="*" element={<NotFoundPage />} />
        </Routes>
      </AuthProvider>
    </BrowserRouter>
  )
}

export default App
