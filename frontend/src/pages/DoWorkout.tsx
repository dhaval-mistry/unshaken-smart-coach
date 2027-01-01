import { useCallback, useEffect, useRef, useState, type Dispatch, type SetStateAction } from 'react'
import { Link, Navigate, Outlet, useMatch, useNavigate, useOutletContext } from 'react-router'
import { ApiError } from '../api/client'
import type { Exercise } from '../api/templates'
import { readWorkout, type Did, type Workout, type WorkoutEntry, type WorkoutSet } from '../api/workouts'
import { Icon } from '../components/icons'
import { Status } from '../components/Status'
import { Tile } from '../components/Tile'
import { useWide } from '../components/useWide'
import { saveProblem, useLoad, useSession } from '../session'
import { PlanProblem, readSet, type SetDraft } from '../templates/plan'
import { useAdding } from '../templates/useAdding'
import { Bell, Elapsed, Rest } from '../workout/Clock'
import { allSets, isDone, keepRest, runningRest, skipRest, toDid, type RestTime } from '../workout/log'
import { Sets } from '../workout/Sets'
import { closeSound, wakeSound } from '../workout/sound'

/** Most people do three sets. What isn't done is left out at the end. */
const FIRST_SETS = 3

type Typed = Record<string, SetDraft>
type Kept = { typed: Typed; openId?: string; rest?: RestTime }
/** "Rest done" shows this long, then the timer goes away by itself. */
const REST_DONE = 5000
/** Keeps typed numbers, the open exercise and the rest while the person looks at another workout screen. */
export function InWorkout() {
  const kept = useState<Kept>({ typed: {} })
  const [{ rest }, setKept] = kept
  const finished = useMatch('/workout/done/:id')
  useEffect(() => {
    if (!rest) return undefined
    const timer = setTimeout(() => setKept((old) => ({ ...old, rest: undefined })), rest.from + rest.seconds * 1000 + REST_DONE - Date.now())
    return () => clearTimeout(timer)
  }, [rest, setKept])
  useEffect(() => {
    const wake = () => void wakeSound()
    document.addEventListener('click', wake)
    return () => {
      document.removeEventListener('click', wake)
      closeSound()
    }
  }, [])
  return <>{rest && !finished && <Bell key={rest.from} rest={rest} />}<Outlet context={kept} /></>
}

export function DoWorkout() {
  const { data, problem, reload } = useLoad(readWorkout)
  if (data) return <Live start={data} />
  if (data === null) return <Navigate to="/" replace />
  return (
    <section className="workout page">
      <div className="bar"><Link to="/" className="text-button"><Icon name="back" />Workouts</Link></div>
      <Status problem={problem} reload={reload} />
    </section>
  )
}

function Live({ start }: { start: Workout }) {
  const { session, send } = useSession()
  const unit = session.preferred_weight_unit
  const wide = useWide()
  const navigate = useNavigate()
  const [workout, setShown] = useState(start)
  // Work that waited its turn must start from the newest workout, not the one it was tapped on.
  const latest = useRef(start)
  const setWorkout = (next: Workout) => { latest.current = next; setShown(next) }
  const [{ typed, openId: chosen, rest }, setKept] = useOutletContext<[Kept, Dispatch<SetStateAction<Kept>>]>()
  const setOpenId = (openId?: string) => setKept((old) => ({ ...old, openId }))
  const [firstId] = useState(() => firstUndone(start)?.id)
  const openId = chosen ?? firstId
  const [editing, setEditing] = useState(false)
  const setRest = useCallback((rest?: RestTime) => setKept((old) => ({ ...old, rest })), [setKept])
  useEffect(() => setRest(runningRest(start)), [start, setRest])
  const [problem, setProblem] = useState('')
  const [waiting, setWaiting] = useState(0)
  const home = `/workout-sessions/${workout.id}`

  const here = useRef(true)
  useEffect(() => {
    here.current = true
    return () => { here.current = false }
  }, [])

  async function refresh() {
    const fresh = await readWorkout()
    if (!here.current) return
    if (fresh?.id === workout.id) setWorkout(fresh)
    else void navigate('/', { replace: true })
    return fresh
  }

  /** Changes take turns, so an older answer never hides a newer one and no tap is lost. */
  const line = useRef(Promise.resolve())
  function change(work: () => Promise<unknown>) {
    if (!waiting) setProblem('')
    setWaiting((count) => count + 1)
    line.current = line.current.then(() => run(work)).then(() => setWaiting((count) => count - 1))
  }
  async function run(work: () => Promise<unknown>) {
    try {
      await work()
    } catch (error) {
      if (error instanceof PlanProblem) setProblem(error.message)
      else if (error instanceof ApiError && (error.status === 404 || error.status === 409)) {
        setProblem('Your workout changed somewhere else. This is the newest.')
        await refresh().catch((again: unknown) => setProblem(saveProblem(again)))
      } else setProblem(saveProblem(error))
    }
  }
  const find = (setId: string) => allSets(latest.current).find(({ id }) => id === setId)

  const log = (entry: WorkoutEntry, set: WorkoutSet, draft: SetDraft) => change(async () => {
    // A second tap waited behind the first.
    if (find(set.id)?.status === 'completed') return
    const kind = entry.measurement_kind_snapshot
    const number = entry.sets.indexOf(set) + 1
    const did = toDid(kind, readSet(kind, draft, number, unit, (words) => { throw new PlanProblem(`${entry.name_snapshot}: ${words}`) }))
    const saved = await send<Did & Pick<WorkoutSet, 'rest_started_at' | 'rest_seconds'>>(`${home}/sets/${set.id}/complete`, { method: 'POST', body: did })
    const next = replaceSet(latest.current, { ...set, ...saved, status: 'completed' })
    setWorkout(next)
    setOpenId(entry.id)
    const from = Date.now()
    keepRest(set.id, from)
    setRest(saved.rest_seconds && !allSets(next).every(isDone) ? { from, seconds: saved.rest_seconds } : undefined)
  })
  // The same number on a retry stops the set from being added twice.
  const adding = useRef<{ entry: string; id: string }>(undefined)
  const addSet = (entry: WorkoutEntry) => change(async () => {
    if (adding.current?.entry !== entry.id) adding.current = { entry: entry.id, id: crypto.randomUUID() }
    await send(`${home}/exercises/${entry.id}/sets`, { method: 'POST', body: { client_operation_id: adding.current.id, set_count: 1 } })
    setOpenId(entry.id)
    await refresh()
    adding.current = undefined
  })
  const remove = (path: string, gone: () => boolean) => change(async () => {
    if (gone()) return
    await send(`${home}/${path}`, { method: 'DELETE' })
    setEditing(false)
    await refresh()
  })
  const addExercises = (picked: Exercise[]) => change(async () => {
    let position = Math.max(0, ...latest.current.exercises.map((entry) => entry.position))
    let first: string | undefined
    try {
      for (const exercise of picked) {
        const added = await send<{ id: string }>(`${home}/exercises`, {
          method: 'POST', body: { exercise_id: exercise.id, position: ++position, set_count: FIRST_SETS },
        })
        first ??= added.id
      }
    } catch (error) {
      // Show what did arrive before asking to try again.
      await refresh().catch(() => undefined)
      setProblem(error instanceof ApiError && error.status === 401 ? saveProblem(error) : 'Not every exercise was added. Please check the list and add the rest.')
      return
    }
    setEditing(false)
    setOpenId(first)
    await refresh()
  })
  const { adding: picker, add } = useAdding(addExercises)
  if (picker) return <div className="workout adding">{picker}</div>

  const open = workout.exercises.find(({ id }) => id === openId) ?? firstUndone(workout) ?? workout.exercises[0]
  const sets = allSets(workout)
  const total = sets.filter(isDone).length
  const next = open ? open.sets.findIndex((set) => !isDone(set)) : -1

  const panel = open && (
    <Sets
      key={open.id}
      entry={open}
      unit={unit}
      typed={typed}
      editing={editing}
      busy={waiting > 0}
      onType={(set, draft) => setKept((old) => ({ ...old, typed: { ...old.typed, [set.id]: draft } }))}
      onLog={(set, draft) => log(open, set, draft)}
      onAddSet={() => addSet(open)}
      onRemoveSet={(set) => remove(`sets/${set.id}`, () => !find(set.id))}
      onRemove={() => remove(`exercises/${open.id}`, () => !latest.current.exercises.some(({ id }) => id === open.id))}
      onEdit={setEditing}
    />
  )
  const resting = rest && (
    <Rest key={rest.from} rest={rest} onSkip={() => { skipRest(workout); setRest(undefined) }} next={next >= 0 ? `Next: set ${next + 1}` : 'Next: choose an exercise'} />
  )
  return (
    <div className="workout page" aria-busy={waiting > 0}>
      <div className="workout-top">
        <div className="heading">
          <div>
            <h1>{workout.name_snapshot}</h1>
            <p className="muted small"><Elapsed since={workout.started_at} />, {total} of {sets.length} {sets.length === 1 ? 'set' : 'sets'}</p>
          </div>
          <Link to="/workout/finish" className="pill primary" aria-disabled={waiting > 0}
            // Wait for the last save, so its problem is not missed.
            onClick={(event) => { if (waiting) event.preventDefault() }}>Finish</Link>
        </div>
        <div className="progress"><div style={{ width: `${sets.length ? (total / sets.length) * 100 : 0}%` }} /></div>
        {problem && <p role="alert">{problem}</p>}
      </div>
      <div className="split">
        <div>
          {!open && <p className="muted">No exercises yet. Add your first one.</p>}
          <ul className="rows">
            {workout.exercises.map((entry) => {
              const here = entry === open
              if (here && !wide) return <li key={entry.id}>{panel}</li>
              const finished = entry.sets.filter(isDone).length
              return (
                <li key={entry.id}>
                  <button className="row" aria-current={here ? 'true' : undefined} onClick={() => { setOpenId(entry.id); setEditing(false) }}>
                    <Tile name={entry.name_snapshot} picture={entry.picture} />
                    <strong className="words">{entry.name_snapshot}</strong>
                    {finished === entry.sets.length
                      ? <span className="finished" role="img" aria-label="Done"><Icon name="check" /></span>
                      : <span className="muted small">{finished} of {entry.sets.length}</span>}
                  </button>
                </li>
              )
            })}
          </ul>
          <button className="text-button" onClick={add}><Icon name="add" />Add exercise</button>
        </div>
        {wide && <div className="stack">{panel}{resting}</div>}
      </div>
      {!wide && resting && <div className="footer">{resting}</div>}
    </div>
  )
}

const firstUndone = (workout: Workout) => workout.exercises.find((entry) => !entry.sets.every(isDone))

const replaceSet = (workout: Workout, saved: WorkoutSet): Workout => ({
  ...workout,
  exercises: workout.exercises.map((entry) => ({ ...entry, sets: entry.sets.map((set) => (set.id === saved.id ? saved : set)) })),
})
