import { useState } from 'react'
import { ApiError } from '../api/client'
import { signOut, type Session } from '../api/session'

export function Profile({ session, onSignedOut }: { session: Session; onSignedOut: () => void }) {
  const [busy, setBusy] = useState(false)
  const [problem, setProblem] = useState('')

  async function leave() {
    setBusy(true)
    setProblem('')
    try {
      await signOut(session.csrf_token)
      onSignedOut()
    } catch (error) {
      if (error instanceof ApiError && error.status === 401) return onSignedOut()
      setProblem("You're still signed in. Please try again.")
      setBusy(false)
    }
  }

  return (
    <div className="stack narrow">
      <h1>Profile</h1>
      <p>{session.display_name}</p>
      <p className="muted">Weight in {session.preferred_weight_unit === 'lb' ? 'pounds (lb)' : 'kilograms (kg)'}</p>
      {problem && <p role="alert">{problem}</p>}
      <button className="button" disabled={busy} onClick={leave}>Sign out</button>
    </div>
  )
}
