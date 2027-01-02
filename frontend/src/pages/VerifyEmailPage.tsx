import { useState, type FormEvent } from 'react'
import { Link, useSearchParams } from 'react-router-dom'
import AuthLayout from '../features/auth/AuthLayout'
import {
  resendVerification,
  verifyEmail,
} from '../features/auth/auth'

export default function VerifyEmailPage() {
  const [searchParams] = useSearchParams()

  const [token, setToken] = useState(searchParams.get('token') ?? '')
  const [email, setEmail] = useState('')
  const [verificationMessage, setVerificationMessage] = useState('')
  const [resendMessage, setResendMessage] = useState('')
  const [verificationError, setVerificationError] = useState('')
  const [resendError, setResendError] = useState('')
  const [verifying, setVerifying] = useState(false)
  const [resending, setResending] = useState(false)

  async function handleVerify(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()
    setVerificationError('')
    setVerificationMessage('')
    setVerifying(true)

    try {
      const response = await verifyEmail(token.trim())
      setVerificationMessage(response.detail)
    } catch (err) {
      setVerificationError(
        err instanceof Error
          ? err.message
          : 'Email verification failed. Please try again.',
      )
    } finally {
      setVerifying(false)
    }
  }

  async function handleResend(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()
    setResendError('')
    setResendMessage('')
    setResending(true)

    try {
      const response = await resendVerification(email.trim())
      setResendMessage(response.detail)
    } catch (err) {
      setResendError(
        err instanceof Error
          ? err.message
          : 'Unable to resend the verification email. Please try again.',
      )
    } finally {
      setResending(false)
    }
  }

  return (
    <AuthLayout
      eyebrow="ACCOUNT VERIFICATION"
      title="Confirm your email address."
      description="Verify the email address associated with your account before signing in to DCP."
      footer={
        <p>
          Already verified? <Link to="/login">Continue to sign in</Link>
        </p>
      }
    >
      <div className="auth-form-heading">
        <h2>Verify email</h2>
        <p>Use the verification link sent to your registered email address.</p>
      </div>

      <form className="auth-form" onSubmit={handleVerify}>
        <label htmlFor="verification-token">Verification token</label>
        <textarea
          id="verification-token"
          className="auth-token-input"
          value={token}
          onChange={(event) => setToken(event.target.value)}
          placeholder="Paste your verification token"
          required
          rows={3}
        />

        {verificationError && (
          <p className="auth-error" role="alert">{verificationError}</p>
        )}

        {verificationMessage && (
          <p className="auth-success-message" role="status">
            {verificationMessage}
          </p>
        )}

        <button
          className="auth-submit"
          type="submit"
          disabled={verifying || !token.trim()}
        >
          {verifying ? 'Verifying...' : 'Verify email'}
          <span aria-hidden="true">→</span>
        </button>
      </form>

      <div className="auth-secondary-section">
        <h3>Didn't receive an email?</h3>
        <p>Request another verification email using your registered address.</p>

        <form className="auth-form" onSubmit={handleResend}>
          <label htmlFor="resend-email">Email address</label>
          <input
            id="resend-email"
            type="email"
            autoComplete="email"
            value={email}
            onChange={(event) => setEmail(event.target.value)}
            placeholder="you@example.com"
            maxLength={254}
            required
          />

          {resendError && (
            <p className="auth-error" role="alert">{resendError}</p>
          )}

          {resendMessage && (
            <p className="auth-success-message" role="status">
              {resendMessage}
            </p>
          )}

          <button
            className="auth-submit auth-secondary-submit"
            type="submit"
            disabled={resending}
          >
            {resending ? 'Sending...' : 'Resend verification email'}
            <span aria-hidden="true">→</span>
          </button>
        </form>
      </div>
    </AuthLayout>
  )
}
