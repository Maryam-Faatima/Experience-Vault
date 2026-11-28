import { Link } from 'react-router-dom'
import { Brand } from '../components/Layout.jsx'
import '../landing.css'

const STEPS = [
  ['1', 'Import', 'Drop in your CV, GitHub username and certificates. We read them and flag what is missing.'],
  ['2', 'Verify', 'Duplicates are merged and conflicts shown side by side with their sources. You decide.'],
  ['3', 'Tailor', 'Paste a job description. Get a CV built only from your verified evidence, plus a gap list.'],
  ['4', 'Sync', 'Preview your GitHub profile README as a diff. Nothing is pushed until you approve.'],
]

const FEATURES = [
  ['Every claim has a source', 'Each sentence in a generated CV links back to the record it came from.', 'var(--mint)'],
  ['Groundedness audit', 'An auditor checks numbers, technologies and role verbs, and removes what it cannot support.', 'var(--violet)'],
  ['Approval before any push', 'External writes go through a diff and your explicit approval, every time.', 'var(--orange)'],
  ['Duplicates and conflicts', 'Same project on GitHub and your CV? One record, with both sources kept.', 'var(--sky)'],
  ['Hybrid retrieval', 'Keyword and semantic search pick the entries that matter for each job.', 'var(--mint)'],
  ['Ask your vault', 'Questions answered from your own records, with citations you can open.', 'var(--violet)'],
]

function HeroStack() {
  return (
    <div className="lp-stage" aria-hidden>
      <div className="lp-card lp-card-a">
        <div className="lp-card-head"><i style={{ background: 'var(--mint)' }} />Tailored CV</div>
        <div className="lp-line"><b className="lp-tick" />Built a FastAPI service used by 200 students</div>
        <div className="lp-line"><b className="lp-tick" />Led a team of 3 on a retrieval project</div>
        <div className="lp-line lp-line-bad"><b className="lp-cross" />Expert in Kubernetes</div>
        <div className="lp-foot">2 supported, 1 removed</div>
      </div>
      <div className="lp-card lp-card-b">
        <div className="lp-card-head"><i style={{ background: 'var(--violet)' }} />GitHub README</div>
        <div className="lp-diff lp-del">Skills: Python</div>
        <div className="lp-diff lp-add">Skills: Python, React, Docker</div>
        <div className="lp-foot">Waiting for your approval</div>
      </div>
      <div className="lp-card lp-card-c">
        <div className="lp-card-head"><i style={{ background: 'var(--orange)' }} />Job match</div>
        <div className="lp-bar"><span style={{ width: '88%' }} /></div>
        <div className="lp-bar"><span style={{ width: '64%' }} /></div>
        <div className="lp-bar"><span style={{ width: '41%' }} /></div>
        <div className="lp-foot">Ranked by your evidence</div>
      </div>
    </div>
  )
}

export default function Landing() {
  return (
    <div className="landing">
      <header className="lp-nav">
        <Brand />
        <nav className="lp-nav-links" aria-label="Sections">
          <a href="#how">How it works</a>
          <a href="#features">Features</a>
          <a href="#trust">Trust</a>
        </nav>
        <div className="row">
          <Link className="btn btn-outline" to="/login">Log in</Link>
          <Link className="btn btn-primary" to="/signup">Get started</Link>
        </div>
      </header>

      <section className="lp-hero">
        <div className="lp-copy">
          <span className="tag tag-mint">Evidence-grounded career record</span>
          <h1>One verified record. Every CV and profile, in sync.</h1>
          <p>
            Experience Vault reads your CV, repositories and certificates, keeps what you can prove,
            and writes job-tailored CVs where every claim traces back to evidence.
          </p>
          <div className="row">
            <Link className="btn btn-primary lp-cta" to="/signup">Create your vault</Link>
            <a className="btn btn-outline lp-cta" href="#how">See how it works</a>
          </div>
          <ul className="lp-points">
            <li>No invented skills</li>
            <li>Approval before any push</li>
            <li>Delete your data any time</li>
          </ul>
        </div>
        <HeroStack />
      </section>

      <section id="how" className="lp-section">
        <h2>From scattered files to a CV you can defend</h2>
        <ol className="lp-steps">
          {STEPS.map(([n, t, d]) => (
            <li key={n} className="lp-step">
              <span className="lp-num">{n}</span>
              <h3>{t}</h3>
              <p>{d}</p>
            </li>
          ))}
        </ol>
      </section>

      <section id="features" className="lp-section">
        <h2>Built so the AI cannot make things up</h2>
        <div className="lp-grid">
          {FEATURES.map(([t, d, c]) => (
            <article key={t} className="lp-feature">
              <span className="lp-dot" style={{ background: c }} />
              <h3>{t}</h3>
              <p>{d}</p>
            </article>
          ))}
        </div>
      </section>

      <section id="trust" className="lp-section lp-trust">
        <div>
          <h2>You stay in control</h2>
          <p>
            Models only propose wording and structured facts. Counting, ranking, permissions and every external write
            are ordinary, tested code. LinkedIn and Rozee.pk updates are copy-ready text for you to apply yourself.
          </p>
        </div>
        <Link className="btn btn-primary lp-cta" to="/signup">Start with your CV</Link>
      </section>

      <footer className="lp-footer">
        <span>Experience Vault. AI-4009 Generative AI, FAST-NUCES Islamabad.</span>
        <span>Eman Ul Huda, Maryam Fatima, Iman Suleiman</span>
        <a href="https://github.com/Maryam-Faatima/Experience-Vault" target="_blank" rel="noreferrer">Source on GitHub</a>
      </footer>
    </div>
  )
}
