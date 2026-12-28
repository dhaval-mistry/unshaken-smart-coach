import { useCallback } from 'react'
import { Link, useLocation, useParams } from 'react-router'
import { listTemplates, readTemplate } from '../api/templates'
import { readWorkout } from '../api/workouts'
import { Icon } from '../components/icons'
import { Status } from '../components/Status'
import { Tile } from '../components/Tile'
import { useWide } from '../components/useWide'
import { useLoad, useSession } from '../session'
import { count, summary } from '../templates/plan'
import { minutesSince } from '../workout/log'
import { useStart } from '../workout/useStart'

/** A phone shows the list or one template. A wide screen shows both. */
export function Workouts() {
  const wide = useWide()
  const { id } = useParams()
  if (!wide && id) return <TemplateDetail key={id} id={id} back />
  return <TemplateList id={id} wide={wide} />
}

const SAVED = {
  yes: 'Workout saved.',
  'not-template': "Workout saved. Your template changed somewhere else, so it wasn't updated.",
}

function TemplateList({ id, wide }: { id?: string; wide: boolean }) {
  const { data, problem, reload } = useLoad(listTemplates)
  const active = useLoad(readWorkout).data
  const { start, busy, notice } = useStart()
  const { state } = useLocation() as { state: { saved?: keyof typeof SAVED } | null }
  const shown = wide ? id ?? data?.[0]?.id : undefined
  return (
    <div className="split">
      <section className="stack">
        <h1>Workouts</h1>
        {state?.saved && <p role="status" className="note">{SAVED[state.saved]}</p>}
        {active && (
          <Link to="/workout" className="active-workout">
            <span className="words"><strong>{active.name_snapshot}</strong><span className="small">In progress, {minutesSince(active.started_at)} min</span></span>
            <strong>Resume</strong>
          </Link>
        )}
        {!data && <Status problem={problem} reload={reload} />}
        {data?.length === 0 && <p className="muted">No templates yet. Make your first one.</p>}
        {!!data?.length && (
          <ul className="rows">
            {data.map((template) => (
              <li key={template.id} className="startable">
                <Link to={`/templates/${template.id}`} className="row" aria-current={template.id === shown ? 'true' : undefined}>
                  <span className="words">
                    <strong className="big">{template.name}</strong>
                    <span className="muted small">{count(template.exercise_count, 'exercise')}</span>
                  </span>
                </Link>
                {!wide && <button className="pill" aria-label={`Start ${template.name}`} onClick={() => start(template.id)} disabled={busy}>Start</button>}
              </li>
            ))}
          </ul>
        )}
        {data && <Link to="/templates/new" state={{ from: '/' }} className="text-button"><Icon name="add" />New template</Link>}
        {notice}
        {data && <button className="button" onClick={() => start()} disabled={busy}>Start empty workout</button>}
      </section>
      {shown && <TemplateDetail key={shown} id={shown} />}
    </div>
  )
}

function TemplateDetail({ id, back }: { id: string; back?: boolean }) {
  const { session } = useSession()
  const { pathname } = useLocation()
  const { data, problem, reload } = useLoad(useCallback(() => readTemplate(id), [id]))
  const { start, busy, notice } = useStart()
  const sets = data?.exercises.reduce((total, entry) => total + entry.sets.length, 0) ?? 0
  const Title = back ? 'h1' : 'h2'
  return (
    <section className="stack detail">
      {back && <div className="bar"><Link to="/" className="text-button"><Icon name="back" />Workouts</Link></div>}
      {!data && <Status problem={problem} reload={reload} missing="This template isn't here any more." />}
      {data && (
        <>
          <div className="heading">
            <div>
              <Title>{data.name}</Title>
              <p className="muted">{count(data.exercise_count, 'exercise')}, {count(sets, 'set')}</p>
            </div>
            <div className="choices">
              {data.template_type === 'personal' && <Link to={`/templates/${id}/edit`} state={{ from: pathname }} className="button">Edit</Link>}
              {!back && <button className="button primary" onClick={() => start(id)} disabled={busy}>Start workout</button>}
            </div>
          </div>
          {!back && notice}
          <ul className="rows">
            {data.exercises.map((entry) => (
              <li key={entry.position}>
                <Link to={`/exercises/${entry.exercise_id}`} className="row">
                  <Tile name={entry.name} picture={entry.picture} />
                  <span className="words">
                    <strong>{entry.name}</strong>
                    <span className="muted small">{summary(entry, session.preferred_weight_unit)}</span>
                  </span>
                </Link>
              </li>
            ))}
          </ul>
          {back && (
            <div className="start">
              {notice}
              <button className="button primary" onClick={() => start(id)} disabled={busy}>Start workout</button>
            </div>
          )}
        </>
      )}
    </section>
  )
}
