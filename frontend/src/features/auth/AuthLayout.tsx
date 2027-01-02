import type { ReactNode } from 'react'
import { Link } from 'react-router-dom'
import './Auth.css'

interface AuthLayoutProps {
  eyebrow: string
  title: string
  description: string
  children: ReactNode
  footer: ReactNode
}

export default function AuthLayout({
  eyebrow,
  title,
  description,
  children,
  footer,
}: AuthLayoutProps) {
  return (
    <main className="auth-page">
      <header className="auth-header">
        <Link to="/" className="auth-brand" aria-label="DCP homepage">
          <span className="auth-brand-mark">DCP</span>
          <span className="auth-brand-description">
            DIGITAL CREDENTIAL PLATFORM
          </span>
        </Link>
        <Link to="/" className="auth-home-link">Back to homepage</Link>
      </header>

      <div className="auth-layout">
        <section className="auth-intro">
          <p className="auth-eyebrow">{eyebrow}</p>
          <h1>{title}</h1>
          <p className="auth-description">{description}</p>
          <div className="auth-intro-note">
            <span>LEARN.</span>
            <span>PARTICIPATE.</span>
            <span>BE RECOGNISED.</span>
          </div>
        </section>

        <section className="auth-form-panel">
          {children}
          <div className="auth-form-footer">{footer}</div>
        </section>
      </div>
    </main>
  )
}
