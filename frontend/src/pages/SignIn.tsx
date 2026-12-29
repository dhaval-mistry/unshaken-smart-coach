import { Logo } from '../components/icons'

export type SignInProblem = 'failed' | 'not-invited'

const MESSAGES: Record<SignInProblem, string> = {
  failed: "Sign-in didn't work. Please try again.",
  'not-invited': "This Google account isn't invited yet. Ask the owner to add your email.",
}

export function SignIn({ problem }: { problem?: SignInProblem }) {
  return (
    <main className="gate sign-in">
      <div>
        <Logo width={84} />
        <h1 className="hero">Plan it.<br />Lift it.<br />Log it.</h1>
        <p className="muted">UNShaken Smart Coach</p>
      </div>
      <div className="stack">
        {problem && <p role="alert">{MESSAGES[problem]}</p>}
        <a className="button primary" href="/api/v1/auth/google/start">Continue with Google</a>
      </div>
    </main>
  )
}
