import { Link } from 'react-router'
import { Logo } from '../components/icons'

export type SignInProblem = 'failed' | 'not-invited' | 'delete-asked' | 'delete-unsure'

const MESSAGES: Record<SignInProblem, string> = {
  failed: "Sign-in didn't work. Please try again.",
  'not-invited': "This Google account isn't invited yet. Ask the owner to add your email.",
  'delete-asked': 'Your request to delete your account was sent. Changed your mind? Sign in again to keep it.',
  // The request may have worked if only its answer was lost.
  'delete-unsure': "You were signed out, so we can't tell if your delete request was sent. Sign in and ask again.",
}

export function SignIn({ problem }: { problem?: SignInProblem }) {
  return (
    <main className="gate sign-in">
      <div>
        <Logo width={84} />
        <h1 className="hero">Plan it.<br />Lift it.<br />Log it.</h1>
        <p>UNShaken Smart Coach</p>
        <p className="muted">Plan your workouts, log every set, and see how to do each exercise.</p>
      </div>
      <div className="stack">
        {problem && (problem === 'delete-asked'
          ? <p role="status" className="note">{MESSAGES[problem]}</p>
          : <p role="alert">{MESSAGES[problem]}</p>)}
        <a className="button primary" href="/api/v1/auth/google/start">Continue with Google</a>
        <Link className="quiet-link" to="/privacy">Privacy</Link>
      </div>
    </main>
  )
}
