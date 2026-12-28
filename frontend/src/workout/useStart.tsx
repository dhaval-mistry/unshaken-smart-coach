import { useRef, useState } from 'react'
import { useNavigate } from 'react-router'
import { ApiError } from '../api/client'
import { Ask } from '../components/Ask'
import { saveProblem, useSession } from '../session'
import { partOfDay } from './log'

/** What to copy: a template, the sets done in a past workout, or nothing. */
type From = { template_id: string } | { past_workout_id: string }

/** Starts a workout. Show `notice` on the screen. */
export function useStart() {
  const { send } = useSession()
  const navigate = useNavigate()
  const working = useRef(false)
  const [busy, setBusy] = useState(false)
  const [problem, setProblem] = useState('')
  const [another, setAnother] = useState(false)

  async function start(from?: From) {
    if (working.current) return
    working.current = true
    setBusy(true)
    setProblem('')
    try {
      await send('/workout-sessions', {
        method: 'POST',
        body: from ?? { name: partOfDay(new Date().getHours()) },
      })
      void navigate('/workout')
    } catch (error) {
      if (error instanceof ApiError && error.code === 'active_workout_exists') setAnother(true)
      else if (error instanceof ApiError && error.status === 404) {
        setProblem(from && 'past_workout_id' in from ? "These exercises aren't here any more." : "This template isn't here any more.")
      }
      else setProblem(saveProblem(error, "That didn't start. Please try again."))
    }
    working.current = false
    setBusy(false)
  }
  const notice = (
    <>
      {problem && <p role="alert">{problem}</p>}
      {another && (
        <Ask safe title="You have a workout in progress" note="Finish it before you start a new one."
          yes="Resume it" no="Not now" onYes={() => void navigate('/workout')} onNo={() => setAnother(false)} />
      )}
    </>
  )
  return { start, busy, notice }
}
