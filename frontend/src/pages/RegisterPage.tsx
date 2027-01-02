import { useState, type FormEvent } from 'react'
import { Link } from 'react-router-dom'
import AuthLayout from '../features/auth/AuthLayout'
import { register } from '../features/auth/auth'

export default function RegisterPage() {
  const [firstName, setFirstName] = useState('')
  const [lastName, setLastName] = useState('')
  const [email, setEmail] = useState('')
  const [password, setPassword] = useState('')
  const [confirmPassword, setConfirmPassword] = useState('')
  const [error, setError] = useState('')
  const [success, setSuccess] = useState('')
  const [submitting, setSubmitting] = useState(false)

  async function handleSubmit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()
    setError('')
    setSuccess('')

    if (password !== confirmPassword) {
      setError('Your passwords do not match.')
      return
    }

    setSubmitting(true)

    try {
      const response = await register({
        email: email.trim(),
        password,
        first_name: firstName.trim(),
        last_name: lastName.trim(),
      })

      setSuccess(response.detail)
    } catch (err) {
      setError(
        err instanceof Error
          ? err.message
          : 'Unable to create your account. Please try again.',
      )
    } finally {
      setSubmitting(false)
    }
  }

  return (
    <AuthLayout
      eyebrow="GET STARTED"
      title="Make your participation count."
      description="Create your account to take part in your college community and build a verified record of your achievements."
      footer={
        <p>
          Already have an account? <Link to="/login">Sign in</Link>
        </p>
      }
    >
      {success ? (
        <div className="auth-success" role="status">
          <p className="auth-eyebrow">REGISTRATION RECEIVED</p>
          <h2>One more step.</h2>
          <p>{success}</p>
          <p>
            Check the email address you registered with for verification
            instructions before signing in.
          </p>
          <Link className="auth-submit auth-submit-link" to="/login">
            Go to sign in <span aria-hidden="true">→</span>
          </Link>
        </div>
      ) : (
        <>
          <div className="auth-form-heading">
            <h2>Create account</h2>
            <p>Register as a student to get started.</p>
          </div>

          <form className="auth-form" onSubmit={handleSubmit}>
            <div className="auth-name-grid">
              <div>
                <label htmlFor="register-first-name">First name</label>
                <input
                  id="register-first-name"
                  type="text"
                  autoComplete="given-name"
                  value={firstName}
                  onChange={(event) => setFirstName(event.target.value)}
                  maxLength={150}
                />
              </div>

              <div>
                <label htmlFor="register-last-name">Last name</label>
                <input
                  id="register-last-name"
                  type="text"
                  autoComplete="family-name"
                  value={lastName}
                  onChange={(event) => setLastName(event.target.value)}
                  maxLength={150}
                />
              </div>
            </div>

            <label htmlFor="register-email">Email address</label>
            <input
              id="register-email"
              type="email"
              autoComplete="email"
              value={email}
              onChange={(event) => setEmail(event.target.value)}
              placeholder="you@example.com"
              required
              maxLength={254}
            />

            <label htmlFor="register-password">Password</label>
            <input
              id="register-password"
              type="password"
              autoComplete="new-password"
              value={password}
              onChange={(event) => setPassword(event.target.value)}
              placeholder="Create a password"
              required
            />

            <label htmlFor="register-confirm-password">
              Confirm password
            </label>
            <input
              id="register-confirm-password"
              type="password"
              autoComplete="new-password"
              value={confirmPassword}
              onChange={(event) => setConfirmPassword(event.target.value)}
              placeholder="Enter your password again"
              required
            />

            {error && (
              <p className="auth-error" role="alert">{error}</p>
            )}

            <button
              className="auth-submit"
              type="submit"
              disabled={submitting}
            >
              {submitting ? 'Creating account...' : 'Create account'}
              <span aria-hidden="true">→</span>
            </button>
          </form>
        </>
      )}
    </AuthLayout>
  )
}
