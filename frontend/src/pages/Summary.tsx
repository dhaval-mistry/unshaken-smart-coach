import { useCallback } from 'react'
import { Link, useLocation, useParams } from 'react-router'
import { readPast } from '../api/workouts'
import { CopyText } from '../components/CopyText'
import { Status } from '../components/Status'
import { useLoad, useSession } from '../session'
import { asText, onDay, lasted, onlyDone, result, totalLine } from '../workout/log'

/** Shown after Finish. It looks like the text it copies. */
export function Summary() {
  const { id = '' } = useParams()
  const { state } = useLocation() as { state: { saved?: 'yes' | 'not-template' } | null }
  const unit = useSession().session.preferred_weight_unit
  const { data, problem, reload } = useLoad(useCallback(() => readPast(id), [id]))
  return (
    <section className="workout page finish">
      {state?.saved && (
        <p role="status" className="note">
          {state.saved === 'yes' ? 'Workout saved.' : "Workout saved. Your template changed somewhere else, so it wasn't updated."}
        </p>
      )}
      {!data && <Status problem={problem} reload={reload} missing="This workout isn't here any more." />}
      {data && (
        <>
          <div>
            <h1>{data.name_snapshot}</h1>
            <p className="muted">{onDay(data.started_at)}, {lasted(data)}</p>
          </div>
          {onlyDone(data).map((entry) => (
            <div key={entry.id} className="summary">
              <h2>{entry.name_snapshot}</h2>
              <ol>{entry.sets.map((set) => <li key={set.id}>{result(set, unit)}</li>)}</ol>
            </div>
          ))}
          <p><strong>{totalLine(data)}</strong></p>
        </>
      )}
      <div className="stack last">
        {data && <CopyText text={asText(data, unit)} />}
        <Link to="/" replace className="button primary">Done</Link>
      </div>
    </section>
  )
}
