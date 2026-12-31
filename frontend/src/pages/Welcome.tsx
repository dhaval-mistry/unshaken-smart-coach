import { useState, type FormEvent } from 'react'
import { ApiError } from '../api/client'
import { finishSignUp, type WeightUnit } from '../api/session'
import { Logo } from '../components/icons'
import { UnitChoice } from '../components/UnitChoice'

/** Shown once, after the first Google sign-in. */
export function Welcome({ csrfToken, onDone, onExpired }: {
  csrfToken: string
  onDone: () => void
  onExpired: () => void
}) {
  const [name, setName] = useState('')
  const [unit, setUnit] = useState<WeightUnit>('lb')
  const [saving, setSaving] = useState(false)
  const [problem, setProblem] = useState('')

  async function save(event: FormEvent) {
    event.preventDefault()
    if (!name.trim()) return setProblem('Please enter your name.')
    setSaving(true)
    setProblem('')
    try {
      await finishSignUp(csrfToken, name.trim(), unit)
      onDone()
    } catch (error) {
      if (error instanceof ApiError && error.status === 401) return onExpired()
      setProblem("That didn't save. Please try again.")
      setSaving(false)
    }
  }

  return (
    <main className="gate">
      <form className="stack" onSubmit={save} noValidate>
        <Logo width={84} />
        <h1>Welcome</h1>
        <label className="field">Your name
          <input value={name} onChange={(e) => setName(e.target.value)} maxLength={150} autoComplete="given-name" />
        </label>
        <UnitChoice unit={unit} onChange={setUnit} />
        {problem && <p role="alert">{problem}</p>}
        <button className="button primary" disabled={saving}>{saving ? 'Saving…' : 'Continue'}</button>
        {/* A new tab, so a typed name is not lost. */}
        <a className="quiet-link" href="/privacy" target="_blank" rel="noreferrer">Privacy</a>
      </form>
    </main>
  )
}
