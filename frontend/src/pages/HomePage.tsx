import { useState } from 'react'
import '../App.css'

const steps = [
  {
    number: '01',
    title: 'Take part',
    description: 'Discover opportunities and register for college events.',
  },
  {
    number: '02',
    title: 'Get recognised',
    description: 'Earn badges and recognition for your achievements.',
  },
  {
    number: '03',
    title: 'Share with confidence',
    description: 'Keep a verified record of the work you do.',
  },
]

function App() {
  const [menuOpen, setMenuOpen] = useState(false)

  const closeMenu = () => setMenuOpen(false)

  return (
    <main>
      <header className="site-header">
        <a className="brand" href="#home" onClick={closeMenu}>
          <span className="brand-mark">DCP</span>
          <span className="brand-description">DIGITAL CREDENTIAL PLATFORM</span>
        </a>

        <button
          className="menu-toggle"
          type="button"
          aria-label={menuOpen ? 'Close navigation' : 'Open navigation'}
          aria-expanded={menuOpen}
          onClick={() => setMenuOpen(!menuOpen)}
        >
          {menuOpen ? 'CLOSE' : 'MENU'}
        </button>

        <nav className={menuOpen ? 'main-nav is-open' : 'main-nav'}>
          <a href="#journey" onClick={closeMenu}>How it works</a>
          <a href="#events" onClick={closeMenu}>Events</a>
          <a href="#verification" onClick={closeMenu}>Verify</a>
          <a className="nav-signin" href="/login" onClick={closeMenu}>
            Sign in <span aria-hidden="true">↗</span>
          </a>
        </nav>
      </header>

      <section className="hero" id="home">
        <div className="hero-content">
          <p className="eyebrow">A SHARED SPACE FOR COLLEGE COMMUNITIES</p>
          <h1>
            Achievement deserves
            <span> to be recognised.</span>
          </h1>
          <p className="hero-description">
            Discover college events, take part in your community and keep a
            verified record of the work you do.
          </p>
          <div className="hero-actions">
            <a className="button button-dark" href="#events">
              Explore events <span aria-hidden="true">↗</span>
            </a>
            <a className="text-link" href="#verification">
              Verify a credential <span aria-hidden="true">→</span>
            </a>
          </div>
        </div>

        <div className="hero-art" aria-hidden="true">
          <div className="hero-art-top">
            <span>RECOGNITION</span>
            <span>EST. 2027</span>
          </div>
          <div className="hero-art-main">
            <span className="art-star">✳</span>
            <span className="art-word">YOUR</span>
            <span className="art-word art-word-outline">WORK.</span>
            <span className="art-word">YOUR</span>
            <span className="art-word">RECORD.</span>
          </div>
          <div className="hero-art-bottom">
            <span>LEARN · PARTICIPATE · ACHIEVE</span>
            <span>01 / 03</span>
          </div>
        </div>
      </section>

      <section className="journey section-wrap" id="journey">
        <div className="section-heading">
          <div>
            <p className="eyebrow">YOUR ACHIEVEMENTS, IN ONE PLACE</p>
            <h2>From participation<br />to proof.</h2>
          </div>
          <p className="section-intro">
            A connected experience for discovering opportunities, celebrating
            achievement and making recognition count.
          </p>
        </div>

        <div className="steps-grid">
          {steps.map((step) => (
            <article className="step" key={step.number}>
              <span className="step-number">{step.number}</span>
              <div className="step-rule" />
              <h3>{step.title}</h3>
              <p>{step.description}</p>
            </article>
          ))}
        </div>
      </section>

      <section className="events-section" id="events">
        <div className="section-wrap events-inner">
          <div className="events-heading">
            <div>
              <p className="eyebrow">WHAT'S HAPPENING</p>
              <h2>Find your next<br />opportunity.</h2>
            </div>
            <p className="section-intro">
              Discover events hosted by participating colleges and student
              communities. Sign in to explore available opportunities.
            </p>
          </div>

          <div className="events-access">
            <div>
              <span className="access-index">01 / EVENTS</span>
              <h3>Your next experience starts here.</h3>
              <p>Explore events, registration details and your participation status.</p>
            </div>
            <a className="button button-light" href="/login">
              Sign in to explore <span aria-hidden="true">↗</span>
            </a>
          </div>
        </div>
      </section>

      <section className="verification section-wrap" id="verification">
        <div className="verification-copy">
          <p className="eyebrow">CREDENTIALS THAT CAN BE CHECKED</p>
          <h2>Recognition<br />you can verify.</h2>
          <p className="section-intro">
            Every issued credential has a public verification record, making
            achievements easier to check and trust.
          </p>
        </div>

        <div className="verification-panel">
          <span className="verification-symbol" aria-hidden="true">✓</span>
          <p className="eyebrow">PUBLIC CREDENTIAL VERIFICATION</p>
          <h3>Make recognition count.</h3>
          <p>
            Have a credential ID? Use the public verification page to check
            its issuing institution and current status.
          </p>
          <a className="text-link" href="/verify">
            Verify a credential <span aria-hidden="true">↗</span>
          </a>
        </div>
      </section>

      <footer className="site-footer">
        <div className="footer-main">
          <a className="footer-brand" href="#home">DCP</a>
          <div className="footer-description">
            <strong>DIGITAL CREDENTIAL PLATFORM</strong>
            <span>A platform initiative by The Software Society</span>
          </div>
          <a className="footer-top" href="#home">BACK TO TOP ↑</a>
        </div>
        <div className="footer-bottom">
          <span>© 2027 Digital Credential Platform</span>
          <span>BUILT FOR COLLEGE COMMUNITIES</span>
        </div>
      </footer>
    </main>
  )
}

export default App
