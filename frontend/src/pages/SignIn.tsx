import { Logo } from '../components/icons'

export function SignIn({ failed }: { failed: boolean }) {
  return (
    <main className="gate sign-in">
      <div>
        <Logo width={84} />
        <h1 className="hero">Plan it.<br />Lift it.<br />Log it.</h1>
        <p className="muted">UNShaken Smart Coach</p>
      </div>
      <div className="stack">
        {failed && <p role="alert">Sign-in didn't work. Please try again.</p>}
        <a className="button primary" href="/api/v1/auth/google/start">Continue with Google</a>
      </div>
    </main>
  )
}
