import { useState, type FormEvent } from 'react'
import { Link } from 'react-router'
import { api, ApiError } from '../api/client'
import { signOut, type Preferences, type Session } from '../api/session'
import { Ask } from '../components/Ask'
import { LookChoice } from '../components/LookChoice'
import { UnitChoice } from '../components/UnitChoice'
import { saveProblem, useSession } from '../session'
import { PeopleLink } from './People'
import type { SignInProblem } from './SignIn'

export function Profile({ session, onSaved, onSignedOut, onStale }: {
  session: Session
  onSaved: (saved: Preferences) => void
  onSignedOut: (why?: SignInProblem) => void
  onStale: () => void
}) {
  const { send } = useSession()
  const [name, setName] = useState(session.display_name)
  const [unit, setUnit] = useState(session.preferred_weight_unit)
  const [busy, setBusy] = useState(false)
  const [problem, setProblem] = useState('')
  const [saved, setSaved] = useState(false)
  const [asking, setAsking] = useState(false)
  const [askProblem, setAskProblem] = useState('')

  async function save(event: FormEvent) {
    event.preventDefault()
    setSaved(false)
    if (!name.trim()) return setProblem('Please enter your name.')
    setBusy(true)
    setProblem('')
    try {
      const now = await send<Preferences>('/profile', { method: 'PATCH', body: { display_name: name.trim(), preferred_weight_unit: unit } })
      setName(now.display_name)
      setSaved(true)
      onSaved(now)
    } catch (error) {
      setProblem(saveProblem(error))
    }
    setBusy(false)
  }

  async function leave() {
    setBusy(true)
    setProblem('')
    setSaved(false)
    try {
      await signOut(session.csrf_token)
      onSignedOut()
    } catch (error) {
      if (error instanceof ApiError && error.status === 401) return onSignedOut()
      // Signing in again in another tab replaces the session this page knows.
      setBusy(false)
      if (error instanceof ApiError && error.status === 403) return onStale()
      setProblem("You're still signed in. Please try again.")
    }
  }

  async function askToDelete() {
    setBusy(true)
    setAskProblem('')
    try {
      // Not `send`: it would try again with the newest sign-in, which can be another account.
      await api('/profile/delete-request', { method: 'POST', csrfToken: session.csrf_token })
      onSignedOut('delete-asked')
    } catch (error) {
      if (error instanceof ApiError && error.status === 401) return onSignedOut('delete-unsure')
      setAskProblem(error instanceof ApiError && error.status === 403
        ? 'Someone signed in again in another tab, so nothing was deleted. Reload this page, check the name, and try again.'
        : saveProblem(error, "That didn't work. Please try again."))
      setBusy(false)
    }
  }

  return (
    <div className="stack narrow">
      <h1>Profile</h1>
      <form className="stack" onSubmit={save} noValidate>
        <div className="stack" inert={busy}>
          <label className="field">Your name
            <input value={name} maxLength={150} autoComplete="given-name" onChange={(e) => { setName(e.target.value); setSaved(false) }} />
          </label>
          <UnitChoice unit={unit} onChange={(next) => { setUnit(next); setSaved(false) }} />
        </div>
        <p className="muted small">Weights you already saved keep their unit.</p>
        {problem && <p role="alert">{problem}</p>}
        {saved && <p role="status" className="note">Saved.</p>}
        <button className="button primary" disabled={busy}>Save</button>
      </form>
      <LookChoice />
      {session.is_owner && <PeopleLink />}
      <button className="button" disabled={busy} onClick={leave}>Sign out</button>
      <Link className="quiet-link" to="/privacy">Privacy</Link>
      {!session.is_owner && (
        <button className="text-button danger" disabled={busy} onClick={() => { setAskProblem(''); setAsking(true) }}>Delete my account</button>
      )}
      {asking && (
        <Ask
          title="Delete your account?"
          note="You will be signed out now. Your data will be removed after the owner reviews your request. Changed your mind? Sign in again before then to keep your account."
          yes="Delete my account" no="Keep my account" busy={busy} problem={askProblem}
          onYes={askToDelete} onNo={() => setAsking(false)}
        />
      )}
    </div>
  )
}
