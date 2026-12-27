import { useCallback, useEffect, useState } from 'react'
import { Navigate, Route, Routes, useLocation, useNavigate } from 'react-router'
import { readSignInState, type SignInState } from './api/session'
import { Layout } from './components/Layout'
import { Empty } from './pages/Empty'
import { Profile } from './pages/Profile'
import { SignIn } from './pages/SignIn'
import { Welcome } from './pages/Welcome'

type State = SignInState | { step: 'loading' } | { step: 'offline' }

export function App() {
  const [state, setState] = useState<State>({ step: 'loading' })
  const [failed, setFailed] = useState(useLocation().pathname === '/auth/error')
  const navigate = useNavigate()

  const load = useCallback(async () => {
    setState({ step: 'loading' })
    setState(await readSignInState().catch(() => ({ step: 'offline' as const })))
  }, [])
  useEffect(() => { void load() }, [load])

  if (state.step === 'loading') return <main className="gate"><p role="status" className="muted">Loading…</p></main>
  if (state.step === 'offline') {
    return (
      <main className="gate">
        <div className="stack">
          <h1>Can't connect</h1>
          <p className="muted">Check your internet, then try again.</p>
          <button className="button primary" onClick={load}>Try again</button>
        </div>
      </main>
    )
  }
  if (state.step === 'signed-out') return <SignIn failed={failed} />
  if (state.step === 'new') {
    return (
      <Welcome
        csrfToken={state.csrfToken}
        onDone={load}
        onExpired={() => { setFailed(true); setState({ step: 'signed-out' }) }}
      />
    )
  }

  const signedOut = () => {
    setFailed(false)
    setState({ step: 'signed-out' })
    void navigate('/', { replace: true })
  }
  return (
    <Routes>
      <Route element={<Layout name={state.session.display_name} />}>
        <Route index element={<Empty title="Workouts" note="Your templates will show here." />} />
        <Route path="exercises" element={<Empty title="Exercises" note="Your exercises will show here." />} />
        <Route path="history" element={<Empty title="History" note="Your past workouts will show here." />} />
        <Route path="profile" element={<Profile session={state.session} onSignedOut={signedOut} />} />
        <Route path="*" element={<Navigate to="/" replace />} />
      </Route>
    </Routes>
  )
}
