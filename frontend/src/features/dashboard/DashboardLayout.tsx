import { useState } from 'react'
import { NavLink, Outlet, useNavigate } from 'react-router-dom'
import { useAuth } from '../auth/useAuth'
import { dashboardNavigation } from './dashboard-navigation'
import './Dashboard.css'

function formatRole(role: string) {
  return role
    .split('_')
    .map((word) => word.charAt(0) + word.slice(1).toLowerCase())
    .join(' ')
}

export default function DashboardLayout() {
  const { user, signOut } = useAuth()
  const navigate = useNavigate()
  const [menuOpen, setMenuOpen] = useState(false)
  const [signingOut, setSigningOut] = useState(false)

  if (!user) {
    return null
  }

  const name =
    [user.first_name, user.last_name].filter(Boolean).join(' ') ||
    user.email

  const visibleNavigation = dashboardNavigation.filter((item) =>
    item.roles.includes(user.role),
  )

  async function handleSignOut() {
    if (signingOut) return

    setSigningOut(true)

    try {
      await signOut()
    } finally {
      navigate('/login', { replace: true })
    }
  }

  return (
    <div className="dashboard-shell">
      <aside className={`dashboard-sidebar ${menuOpen ? 'is-open' : ''}`}>
        <NavLink
          to="/dashboard"
          className="dashboard-brand"
          onClick={() => setMenuOpen(false)}
        >
          <span className="dashboard-brand-mark">DCP</span>
          <span className="dashboard-brand-description">
            DIGITAL CREDENTIAL PLATFORM
          </span>
        </NavLink>

        <div className="dashboard-sidebar-label">WORKSPACE</div>

        <nav className="dashboard-navigation" aria-label="Dashboard navigation">
          {visibleNavigation.map((item) => (
            <NavLink
              key={item.path}
              to={item.path}
              end={item.path === '/dashboard'}
              className={({ isActive }) =>
                `dashboard-nav-link ${isActive ? 'is-active' : ''}`
              }
              onClick={() => setMenuOpen(false)}
            >
              <span>{item.label}</span>
              <span className="dashboard-nav-arrow" aria-hidden="true">
                →
              </span>
            </NavLink>
          ))}
        </nav>

        <div className="dashboard-sidebar-bottom">
          <div className="dashboard-sidebar-rule" />
          <p>LEARN. PARTICIPATE. BE RECOGNISED.</p>
        </div>
      </aside>

      {menuOpen && (
        <button
          className="dashboard-overlay"
          type="button"
          aria-label="Close navigation"
          onClick={() => setMenuOpen(false)}
        />
      )}

      <div className="dashboard-main">
        <header className="dashboard-topbar">
          <button
            type="button"
            className="dashboard-menu-toggle"
            aria-label={menuOpen ? 'Close navigation' : 'Open navigation'}
            aria-expanded={menuOpen}
            onClick={() => setMenuOpen((open) => !open)}
          >
            {menuOpen ? 'CLOSE' : 'MENU'}
          </button>

          <div className="dashboard-account">
            <div className="dashboard-account-copy">
              <span className="dashboard-account-name">{name}</span>
              <span className="dashboard-account-role">
                {formatRole(user.role)}
              </span>
            </div>

            <button
              type="button"
              className="dashboard-signout"
              onClick={handleSignOut}
              disabled={signingOut}
            >
              {signingOut ? 'Signing out…' : 'Sign out'}
            </button>
          </div>
        </header>

        <main className="dashboard-content">
          <Outlet />
        </main>
      </div>
    </div>
  )
}
