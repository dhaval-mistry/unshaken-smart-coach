import { useCallback, useEffect, useState } from 'react'
import { Navigate, Route, Routes, useLocation, useNavigate } from 'react-router'
import { ApiError } from './api/client'
import { readSignInState, type Preferences, type SignInState } from './api/session'
import { Layout } from './components/Layout'
import { AddNumbers } from './pages/AddNumbers'
import { DoWorkout, InWorkout } from './pages/DoWorkout'
import { EditTemplate } from './pages/EditTemplate'
import { Exercises, MakeExercise } from './pages/Exercises'
import { FinishWorkout } from './pages/FinishWorkout'
import { History } from './pages/History'
import { HowTo } from './pages/HowTo'
import { MyBody } from './pages/MyBody'
import { People } from './pages/People'
import { Privacy } from './pages/Privacy'
import { Profile } from './pages/Profile'
import { Progress } from './pages/Progress'
import { Summary } from './pages/Summary'
import { SignIn, type SignInProblem } from './pages/SignIn'
import { Welcome } from './pages/Welcome'
import { Workouts } from './pages/Workouts'
import { SessionProvider } from './session'

const PROBLEM_PAGES: Record<string, SignInProblem> = { '/auth/error': 'failed', '/auth/not-invited': 'not-invited' }

type State = SignInState | { step: 'loading' } | { step: 'problem'; unreachable: boolean }

export function App() {
  // Open to everyone, so it never waits for the sign-in check.
  return useLocation().pathname === '/privacy' ? <Privacy /> : <Main />
}

function Main() {
  const [state, setState] = useState<State>({ step: 'loading' })
  const [problem, setProblem] = useState(PROBLEM_PAGES[useLocation().pathname])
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
  if (state.step === 'signed-out') return <SignIn problem={problem} />
  if (state.step === 'new') {
    return (
      <Welcome
        csrfToken={state.csrfToken}
        onDone={load}
        onExpired={() => { setProblem('failed'); setState({ step: 'signed-out' }) }}
      />
    )
  }

  const saved = (changes: Preferences) => setState({ ...state, session: { ...state.session, ...changes } })
  const signedOut = (why?: SignInProblem) => {
    setProblem(why)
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
            <Route path="done/:id" element={<Summary />} />
          </Route>
          <Route path="exercises" element={<Exercises />} />
          <Route path="exercises/new" element={<MakeExercise />} />
          <Route path="exercises/:id" element={<HowTo home="/exercises" />} />
          <Route path="progress" element={<Progress />} />
          <Route path="progress/add" element={<AddNumbers />} />
          <Route path="progress/my-body" element={<MyBody onSaved={(unit) => saved({ display_name: state.session.display_name, preferred_weight_unit: unit })} />} />
          <Route path="progress/:day" element={<AddNumbers />} />
          <Route path="history" element={<History />} />
          <Route path="history/:id" element={<History />} />
          <Route path="profile" element={<Profile session={state.session} onSaved={saved} onSignedOut={signedOut} onStale={load} />} />
          {state.session.is_owner && <Route path="people/:id?" element={<People />} />}
          <Route path="auth/welcome-back" element={<Navigate to="/" replace state={{ welcomeBack: true }} />} />
          <Route path="*" element={<Navigate to="/" replace />} />
        </Route>
      </Routes>
    </SessionProvider>
  )
}
