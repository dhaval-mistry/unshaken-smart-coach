import { useCallback } from 'react'
import { Link, useParams } from 'react-router'
import { listPast, readPast } from '../api/workouts'
import { Icon } from '../components/icons'
import { Status } from '../components/Status'
import { Tile } from '../components/Tile'
import { usePages } from '../components/usePages'
import { useWide } from '../components/useWide'
import { useLoad, useSession } from '../session'
import { count } from '../templates/plan'
import { isDone, result, when } from '../workout/log'

/** A phone shows the list or one workout. A wide screen shows both. */
export function History() {
  const wide = useWide()
  const { id } = useParams()
  if (!wide && id) return <Past key={id} id={id} back />
  return <PastList id={id} wide={wide} />
}

function PastList({ id, wide }: { id?: string; wide: boolean }) {
  const { items, more, problem, reload } = usePages(listPast)
  const shown = wide ? id ?? items?.[0]?.id : undefined
  return (
    <div className="split">
      <section className="stack">
        <h1>History</h1>
        {!items && <Status problem={problem} reload={reload} />}
        {items?.length === 0 && <p className="muted">No workouts yet. Finish one and it shows here.</p>}
        {!!items?.length && (
          <ul className="rows">
            {items.map((workout) => (
              <li key={workout.id}>
                <Link to={`/history/${workout.id}`} className="row" aria-current={workout.id === shown ? 'true' : undefined}>
                  <span className="words">
                    <strong>{workout.name_snapshot}</strong>
                    <span className="muted small">{when(workout)}</span>
                  </span>
                  {!wide && <span className="muted next"><Icon name="next" /></span>}
                </Link>
              </li>
            ))}
          </ul>
        )}
        {more}
      </section>
      {shown && <Past key={shown} id={shown} />}
    </div>
  )
}

/** Only what was done. Sets that were not done are never mentioned. */
function Past({ id, back }: { id: string; back?: boolean }) {
  const unit = useSession().session.preferred_weight_unit
  const { data, problem, reload } = useLoad(useCallback(() => readPast(id), [id]))
  const entries = data?.exercises.map((entry) => ({ ...entry, sets: entry.sets.filter(isDone) })).filter(({ sets }) => sets.length) ?? []
  const Title = back ? 'h1' : 'h2'
  return (
    <section className="stack detail">
      {back && <div className="bar"><Link to="/history" className="text-button"><Icon name="back" />History</Link></div>}
      {!data && <Status problem={problem} reload={reload} missing="This workout isn't here any more." />}
      {data && (
        <>
          <div>
            <Title>{data.name_snapshot}</Title>
            <p className="muted">{when(data)}, {count(entries.reduce((total, { sets }) => total + sets.length, 0), 'set')}</p>
          </div>
          <ul className="rows">
            {entries.map((entry) => {
              const words = (
                <>
                  <Tile name={entry.name_snapshot} picture={entry.picture} />
                  <span className="words">
                    <strong>{entry.name_snapshot}</strong>
                    <span className="did">{entry.sets.map((set) => <span key={set.id}>{result(set, unit)}</span>)}</span>
                  </span>
                </>
              )
              return (
                <li key={entry.id}>
                  {entry.exercise_id ? <Link to={`/exercises/${entry.exercise_id}`} className="row">{words}</Link> : <div className="row">{words}</div>}
                </li>
              )
            })}
          </ul>
        </>
      )}
    </section>
  )
}
