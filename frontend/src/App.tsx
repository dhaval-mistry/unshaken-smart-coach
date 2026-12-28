import { useCallback, useEffect, useState } from 'react'
import { Navigate, Route, Routes, useLocation, useNavigate } from 'react-router'
import { ApiError } from './api/client'
import { readSignInState, type Preferences, type SignInState } from './api/session'
import { Layout } from './components/Layout'
import { DoWorkout, InWorkout } from './pages/DoWorkout'
import { EditTemplate } from './pages/EditTemplate'
import { Exercises, MakeExercise } from './pages/Exercises'
import { FinishWorkout } from './pages/FinishWorkout'
import { History } from './pages/History'
import { HowTo } from './pages/HowTo'
import { Profile } from './pages/Profile'
import { SignIn } from './pages/SignIn'
import { Welcome } from './pages/Welcome'
import { Workouts } from './pages/Workouts'
import { SessionProvider } from './session'

type State = SignInState | { step: 'loading' } | { step: 'problem'; unreachable: boolean }

export function App() {
  const [state, setState] = useState<State>({ step: 'loading' })
  const [failed, setFailed] = useState(useLocation().pathname === '/auth/error')
  const navigate = useNavigate()

  const load = useCallback(async () => {
    setState({ step: 'loading' })
    setState(await readSignInState().catch((error: unknown) => ({
      step: 'problem' as const,
      unreachable: error instanceof ApiError && error.status === 0,
    })))
  }, [])
  useEffect(() => { void load() }, [load])

  if (state.step === 'loading') return <main className="gate"><p role="status" className="muted">Loading…</p></main>
  if (state.step === 'problem') {
    return (
      <main className="gate">
        <div className="stack">
          <h1>{state.unreachable ? "Can't connect" : 'Something went wrong'}</h1>
          <p className="muted">
            {state.unreachable ? 'Check your internet, then try again.' : "It's our side, not yours. Please try again soon."}
          </p>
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

  const saved = (changes: Preferences) => setState({ ...state, session: { ...state.session, ...changes } })
  const signedOut = () => {
    setFailed(false)
    setState({ step: 'signed-out' })
    void navigate('/', { replace: true })
  }
  return (
    <SessionProvider session={state.session} onSignedOut={load}>
      <Routes>
        <Route path="templates/new" element={<EditTemplate />} />
        <Route path="templates/:id/edit" element={<EditTemplate />} />
        <Route path="templates/:id/copy" element={<EditTemplate copy />} />
        <Route element={<Layout name={state.session.display_name} />}>
          <Route index element={<Workouts />} />
          <Route path="templates/:id" element={<Workouts />} />
          <Route path="workout" element={<InWorkout />}>
            <Route index element={<DoWorkout />} />
            <Route path="finish" element={<FinishWorkout />} />
            <Route path="how/:id" element={<HowTo home="/workout" />} />
          </Route>
          <Route path="exercises" element={<Exercises />} />
          <Route path="exercises/new" element={<MakeExercise />} />
          <Route path="exercises/:id" element={<HowTo home="/exercises" />} />
          <Route path="history" element={<History />} />
          <Route path="history/:id" element={<History />} />
          <Route path="profile" element={<Profile session={state.session} onSaved={saved} onSignedOut={signedOut} onStale={load} />} />
          <Route path="*" element={<Navigate to="/" replace />} />
        </Route>
      </Routes>
    </SessionProvider>
  )
}
