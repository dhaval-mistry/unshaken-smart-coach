import { useCallback, useState, type ReactNode } from 'react'
import { useLocation, useNavigate, useParams } from 'react-router'
import { readExercise, readLastTimes, type ExerciseDetail } from '../api/exercises'
import { Icon } from '../components/icons'
import { Status } from '../components/Status'
import { useLoad, useSession } from '../session'
import { result } from '../workout/log'

/** The picture, the steps and your last times. `home` is where Back goes when there is no page before this one. */
export function HowTo({ home }: { home: string }) {
  const { id = '' } = useParams()
  const { key } = useLocation()
  const navigate = useNavigate()
  return <About id={id} during={home === '/workout'} onBack={() => { if (key === 'default') void navigate(home); else void navigate(-1) }} />
}

/** `stay` keeps the screen behind it when the person is signed out. `children` come after the details. */
export function About({ id, during, stay, onBack, children }: {
  id: string
  during?: boolean
  stay?: boolean
  onBack: () => void
  children?: ReactNode
}) {
  const { data, problem, reload } = useLoad(useCallback(() => readExercise(id), [id]), { stay })
  return (
    <section className={during ? 'page how-to during' : 'page how-to'}>
      <div className="bar"><button className="text-button" onClick={onBack}><Icon name="back" />Back</button></div>
      {!data && <Status problem={problem} reload={reload} missing="This exercise isn't here any more." />}
      {data && (
        <>
          {data.picture && <Picture key={data.id} exercise={data} />}
          <div>
            <h1>{data.name}</h1>
            <p className="muted">{about(data)}</p>
          </div>
          {data.steps.length > 0 && <ol className="steps">{data.steps.map((step, index) => <li key={index}>{step}</li>)}</ol>}
          <LastTimes id={id} />
          {data.credit && (
            <p className="muted small">
              Picture and steps: <a href={data.credit.url} target="_blank" rel="noreferrer">{data.credit.name}</a> by {data.credit.author},{' '}
              <a href={data.credit.license_url} target="_blank" rel="noreferrer">{data.credit.license}</a>. We made the still pictures from the moving ones.
            </p>
          )}
          {children}
        </>
      )}
    </section>
  )
}

function about({ body_part, equipment, source_type }: ExerciseDetail) {
  const needs = equipment.length ? `Needs ${equipment.join(', ')}` : source_type === 'provider' && 'No equipment'
  return [body_part !== 'None' && body_part, needs].filter(Boolean).join('. ')
}

/** Stays still until you press play. */
function Picture({ exercise }: { exercise: ExerciseDetail }) {
  const [playing, setPlaying] = useState(false)
  const [broken, setBroken] = useState(false)
  if (broken) return null
  return (
    <div className="picture">
      <img src={playing ? exercise.moving_picture! : exercise.picture!} alt={`How to do ${exercise.name}`}
        onError={() => { if (playing) setPlaying(false); else setBroken(true) }} />
      {exercise.moving_picture && (
        <button aria-label={playing ? 'Pause' : 'Play'} onClick={() => setPlaying(!playing)}>
          <svg aria-hidden="true" width="22" height="22" viewBox="0 0 10 10" fill="currentColor">
            <path d={playing ? 'M2 1h2v8H2zM6 1h2v8H6z' : 'M2.5 1l6 4-6 4z'} />
          </svg>
        </button>
      )}
    </div>
  )
}

/** Only a help. If it can't load, the steps still show. */
function LastTimes({ id }: { id: string }) {
  const unit = useSession().session.preferred_weight_unit
  const { data } = useLoad(useCallback(() => readLastTimes(id), [id]), { stay: true })
  if (!data?.length) return null
  return (
    <section>
      <h2>Last times</h2>
      <ul className="rows">
        {data.map((set) => (
          <li key={set.session_id} className="past">
            <span className="muted">{new Date(set.started_at).toLocaleDateString(undefined, { month: 'short', day: 'numeric' })}</span>
            <strong>{result(set, unit)}</strong>
          </li>
        ))}
      </ul>
    </section>
  )
}
