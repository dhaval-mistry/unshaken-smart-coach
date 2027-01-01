import { useCallback, useState } from 'react'
import { Link, Navigate, useNavigate } from 'react-router'
import { ApiError } from '../api/client'
import { readTemplate } from '../api/templates'
import { readWorkout, type Workout } from '../api/workouts'
import { Ask } from '../components/Ask'
import { Icon } from '../components/icons'
import { Status } from '../components/Status'
import { saveProblem, useLoad, useSession } from '../session'
import { count } from '../templates/plan'
import { allSets, isDone, minutesSince, withToday } from '../workout/log'

export function FinishWorkout() {
  const { data, problem, reload } = useLoad(readWorkout)
  const [changed, setChanged] = useState(false)
  const [update, setUpdate] = useState(false)
  if (data === null) return <Navigate to="/" replace />
  return (
    <section className="workout page finish">
      <div className="bar"><Link to="/workout" replace className="text-button"><Icon name="back" />Keep going</Link></div>
      {changed && <p role="alert">Your workout changed somewhere else. Please check it, then finish.</p>}
      {data ? <Finish workout={data} update={update} setUpdate={setUpdate} onChanged={() => { setChanged(true); reload() }} /> : <Status problem={problem} reload={reload} />}
    </section>
  )
}

function Finish({ workout, update, setUpdate, onChanged }: {
  workout: Workout
  update: boolean
  setUpdate: (update: boolean) => void
  onChanged: () => void
}) {
  const { send } = useSession()
  const navigate = useNavigate()
  const [busy, setBusy] = useState(false)
  const [problem, setProblem] = useState('')
  const [discarding, setDiscarding] = useState(false)
  // No answer, or a deleted template, only means there is nothing to offer.
  const source = workout.source_template_id
  const template = useLoad(useCallback(async () => (source ? readTemplate(source) : null), [source]), { stay: true }).data
  // Today's sets belong to the template as it was at the start.
  const edited = !!template && template.version !== workout.source_template_version
  const canUpdate = template?.template_type === 'personal' && !edited

  const home = `/workout-sessions/${workout.id}`
  const sets = allSets(workout)
  const done = sets.filter(isDone).length
  const left = sets.length - done
  const minutes = minutesSince(workout.started_at)
  const leave = (saved?: 'yes' | 'not-template') =>
    void (saved ? navigate(`/workout/done/${workout.id}`, { replace: true, state: { saved } }) : navigate('/', { replace: true }))

  async function finish() {
    setBusy(true)
    setProblem('')
    try {
      for (const entry of workout.exercises) {
        const undone = entry.sets.filter((set) => !isDone(set))
        const paths = undone.length === entry.sets.length ? [`exercises/${entry.id}`] : undone.map((set) => `sets/${set.id}`)
        for (const path of paths) {
          await send(`${home}/${path}`, { method: 'DELETE' }).catch((error: unknown) => {
            // An earlier try already removed it.
            if (!(error instanceof ApiError && error.status === 404)) throw error
          })
        }
      }
      const saved = await send<{ template_update: string }>(`${home}/finish`, {
        method: 'POST',
        body: update && canUpdate
          ? { update_template: true, expected_version: template.version, target_plan: withToday(template, workout) }
          : { update_template: false },
      })
      leave(saved.template_update === 'conflict' ? 'not-template' : 'yes')
    } catch (error) {
      setBusy(false)
      if (!(error instanceof ApiError)) throw error
      if (error.code === 'workout_already_finished') {
        // An earlier try did it, but its answer was lost. Asking again tells how it went.
        const saved = await send<{ template_update: string }>(`${home}/finish`, { method: 'POST', body: { update_template: false } }).catch(() => null)
        return leave(saved?.template_update === 'conflict' ? 'not-template' : 'yes')
      }
      if (update && (error.status === 404 || error.status === 422)) {
        setUpdate(false)
        return setProblem("Your template can't be updated. You can still finish your workout.")
      }
      if (error.status === 404 || error.status === 409) return onChanged()
      setProblem(saveProblem(error))
    }
  }

  async function discard() {
    setBusy(true)
    setProblem('')
    try {
      await send(`${home}/cancel`, { method: 'POST', body: { action: 'discard', confirm_discard_completed_work: true } })
      leave()
    } catch (error) {
      if (error instanceof ApiError && error.status === 404) return leave()
      if (error instanceof ApiError && error.code === 'workout_already_finished') return leave('yes')
      setBusy(false)
      setProblem(saveProblem(error, "That didn't work. Please try again."))
    }
  }

  return (
    <>
      <h1>{done ? 'Nice work' : 'Nothing logged yet'}</h1>
      {done > 0 && (
        <>
          <div className="numbers">
            <p><strong>{minutes}</strong>{minutes === 1 ? 'minute' : 'minutes'}</p>
            <p><strong>{done}</strong>{done === 1 ? 'set' : 'sets'}</p>
          </div>
          {left > 0 && (
            <div className="note">
              <strong>{count(left, 'set')} not done</strong>
              <p>{left === 1 ? 'It is' : 'They are'} left out. Your workout still counts as complete.</p>
            </div>
          )}
          {edited && <p className="muted small">Your template changed during this workout, so today's numbers can't go into it.</p>}
          {canUpdate && (
            <label className="choice">
              <span className="words"><strong>Update my template</strong><span className="muted small">Use today's weights and reps next time</span></span>
              <input type="checkbox" checked={update} disabled={busy} onChange={(e) => setUpdate(e.target.checked)} />
            </label>
          )}
        </>
      )}
      <div className="stack last">
        {problem && !discarding && <p role="alert">{problem}</p>}
        {done > 0 && <button className="button primary" onClick={finish} disabled={busy}>{busy && !discarding ? 'Saving…' : 'Finish workout'}</button>}
        <button className="text-button danger" onClick={() => { setProblem(''); setDiscarding(true) }} disabled={busy}>Discard workout</button>
      </div>
      {discarding && (
        <Ask title="Discard this workout?" note={done ? 'The sets you logged will be deleted.' : undefined} yes={busy ? 'Discarding…' : 'Discard'} no="Keep it"
          busy={busy} problem={problem} onYes={discard} onNo={() => { setProblem(''); setDiscarding(false) }} />
      )}
    </>
  )
}
