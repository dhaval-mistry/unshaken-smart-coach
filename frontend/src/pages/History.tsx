import { useCallback } from 'react'
import { Link, useParams } from 'react-router'
import { listPast, readPast } from '../api/workouts'
import { CopyText } from '../components/CopyText'
import { Icon } from '../components/icons'
import { Status } from '../components/Status'
import { Tile } from '../components/Tile'
import { usePages } from '../components/usePages'
import { useWide } from '../components/useWide'
import { useLoad, useSession } from '../session'
import { count } from '../templates/plan'
import { asText, byMonth, lasted, onlyDone, result, totalWords, when } from '../workout/log'
import { useStart } from '../workout/useStart'

/** A phone shows the list or one workout. A wide screen shows both. */
export function History() {
  const wide = useWide()
  const { id } = useParams()
  if (!wide && id) return <Past key={id} id={id} back />
  return <PastList id={id} wide={wide} />
}

function PastList({ id, wide }: { id?: string; wide: boolean }) {
  const unit = useSession().session.preferred_weight_unit
  const { items, more, whole, problem, reload } = usePages(listPast)
  const months = byMonth(items ?? [])
  const shown = wide ? id ?? items?.[0]?.id : undefined
  return (
    <div className="split">
      <section className="stack">
        <h1>History</h1>
        {!items && <Status problem={problem} reload={reload} />}
        {items?.length === 0 && <p className="muted">No workouts yet. Finish one and it shows here.</p>}
        {months.map((month, index) => (
          <section key={month.name}>
            <div className="month">
              <h2 className="group">{month.name}</h2>
              {/* The oldest month can have more to load, so its number would be wrong. */}
              {(whole || index < months.length - 1) && <span className="muted small">{count(month.workouts.length, 'workout')}</span>}
            </div>
            <ul className="rows cards">
              {month.workouts.map((workout) => (
                // Counted over the whole list, so the turns go on into the next month.
                <li key={workout.id} className={items!.indexOf(workout) % 2 ? undefined : 'shaded'}>
                  <Link to={`/history/${workout.id}`} className="row" aria-current={workout.id === shown ? 'true' : undefined}>
                    <span className="words">
                      <strong>{workout.name_snapshot}</strong>
                      <span className="muted small">{when(workout.started_at)}</span>
                      <span className="best">
                        <span className="best-title">Best set</span>
                        {workout.exercises.map((entry, at) => (
                          <span key={at}>
                            <span>{entry.set_count} × {entry.name_snapshot}</span>
                            <span>{result(entry.best_set, unit)}</span>
                          </span>
                        ))}
                      </span>
                      <span className="small">{lasted(workout)}{totalWords(workout.total_weight)}</span>
                    </span>
                  </Link>
                </li>
              ))}
            </ul>
          </section>
        ))}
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
  const entries = data ? onlyDone(data) : []
  const { start, busy, notice } = useStart()
  const Title = back ? 'h1' : 'h2'
  const again = entries.some((entry) => entry.exercise_id) && (
    <button className="button primary" onClick={() => start({ past_workout_id: id })} disabled={busy}>Do it again</button>
  )
  return (
    <section className="stack detail">
      {back && <div className="bar"><Link to="/history" className="text-button"><Icon name="back" />History</Link></div>}
      {!data && <Status problem={problem} reload={reload} missing="This workout isn't here any more." />}
      {data && (
        <>
          <div className="heading">
            <div>
              <Title>{data.name_snapshot}</Title>
              <p className="muted">{when(data.started_at)}</p>
              <p className="muted">
                {lasted(data)}, {count(entries.reduce((total, { sets }) => total + sets.length, 0), 'set')}{totalWords(data.total_weight)}
              </p>
            </div>
            {!back && again && <div className="choices">{again}</div>}
          </div>
          {!back && notice}
          {entries.length > 0 && <CopyText text={asText(data, unit)} />}
          <ul className="rows">
            {entries.map((entry) => {
              const words = (
                <>
                  <Tile name={entry.name_snapshot} picture={entry.picture} />
                  <span className="words">
                    <strong>{entry.name_snapshot}</strong>
                    <span className="did">
                      {entry.sets.map((set, at) => <span key={set.id}><span className="turn" aria-hidden="true">{at + 1}</span> {result(set, unit)}</span>)}
                    </span>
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
          {back && again && <div className="start">{notice}{again}</div>}
        </>
      )}
    </section>
  )
}
