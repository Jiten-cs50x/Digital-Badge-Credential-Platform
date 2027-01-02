import { Link } from 'react-router-dom'
import { useAuth } from '../features/auth/useAuth'
import { dashboardNavigation } from '../features/dashboard/dashboard-navigation'

function formatRole(role: string) {
  return role
    .split('_')
    .map((word) => word.charAt(0) + word.slice(1).toLowerCase())
    .join(' ')
}

export default function DashboardPage() {
  const { user } = useAuth()

  if (!user) return null

  const name = user.first_name || 'there'

  const shortcuts = dashboardNavigation.filter(
    (item) => item.path !== '/dashboard' && item.roles.includes(user.role),
  )

  return (
    <>
      <section>
        <p className="dashboard-page-eyebrow">
          {formatRole(user.role)} WORKSPACE
        </p>

        <h1 className="dashboard-page-title">
          Welcome, {name}.
        </h1>

        <p className="dashboard-page-description">
          Your Digital Credential Platform workspace. Access the tools and
          information available to your account from here.
        </p>
      </section>

      <div className="dashboard-welcome-rule" />

      <section aria-labelledby="dashboard-shortcuts-heading">
        <h2
          className="dashboard-section-title"
          id="dashboard-shortcuts-heading"
        >
          Your workspace
        </h2>

        <div className="dashboard-shortcuts">
          {shortcuts.map((item) => (
            <Link
              className="dashboard-shortcut"
              to={item.path}
              key={item.path}
            >
              <strong>{item.label}</strong>
              <span>{item.description}</span>
              <span className="dashboard-shortcut-arrow" aria-hidden="true">
                →
              </span>
            </Link>
          ))}
        </div>
      </section>
    </>
  )
}
