import { useCallback, useState } from 'react'
import { Link, useLocation, useParams } from 'react-router'
import { listTemplates, readNext, readTemplate, type TemplateSummary } from '../api/templates'
import { readWorkout } from '../api/workouts'
import { Icon } from '../components/icons'
import { Status } from '../components/Status'
import { Tile } from '../components/Tile'
import { useWide } from '../components/useWide'
import { useLoad, useSession } from '../session'
import { OrderList } from '../templates/OrderList'
import { count, summary } from '../templates/plan'
import { useOrder } from '../templates/useOrder'
import { minutesSince, onDay } from '../workout/log'
import { useStart } from '../workout/useStart'

/** A phone shows the list or one template. A wide screen shows both. */
export function Workouts() {
  const wide = useWide()
  const { id } = useParams()
  if (!wide && id) return <TemplateDetail key={id} id={id} back />
  return <TemplateList id={id} wide={wide} />
}

const BASIC = 'unshaken-basic-templates'
/** Open until the person closes it. This device remembers. */
function basicShown() {
  try {
    return localStorage.getItem(BASIC) !== 'closed'
  } catch {
    return true
  }
}
function keepBasicShown(shown: boolean) {
  try {
    localStorage.setItem(BASIC, shown ? 'open' : 'closed')
  } catch {
    // Private windows can refuse. Then it opens again next time.
  }
}

function TemplateList({ id, wide }: { id?: string; wide: boolean }) {
  const { data, problem, reload } = useLoad(listTemplates)
  const workout = useLoad(readWorkout)
  const active = workout.data
  const { start, busy, notice } = useStart()
  const { session } = useSession()
  const { state } = useLocation() as { state: { welcomeBack?: boolean } | null }
  // Only a help. If it can't load, the list still shows.
  const next = useLoad(readNext, { stay: true })
  const { own, move, problem: unsaved } = useOrder(data?.filter((one) => one.template_type === 'personal') ?? [], reload, next.reload)
  const [ordering, setOrdering] = useState(false)
  // While it loads, the card keeps its place. A list that jumps down can start the wrong template.
  const today = active === null ? next.data?.template : undefined
  const showNext = own.length > 0 && !ordering && !active && !workout.problem && !next.problem && today !== null
  const basic = data?.filter((one) => one.template_type === 'sample') ?? []
  const [showBasic, setShowBasic] = useState(basicShown)
  const shown = wide ? id ?? (own[0] ?? basic[0])?.id : undefined
  const rows = (templates: TemplateSummary[]) => (
    <ul className="rows">
      {templates.map((template) => (
        <li key={template.id} className="startable">
          <Link to={`/templates/${template.id}`} className="row" aria-current={template.id === shown ? 'true' : undefined}>
            <span className="words">
              <strong className="big">{template.name}</strong>
              <span className="muted small">{count(template.exercise_count, 'exercise')}</span>
            </span>
          </Link>
          {!wide && <button className="pill" aria-label={`Start ${template.name}`} onClick={() => start({ template_id: template.id })} disabled={busy}>Start</button>}
        </li>
      ))}
    </ul>
  )
  return (
    <div className="split">
      <section className="stack">
        <h1>Workouts</h1>
        {state?.welcomeBack && (
          <p role="status" className="note">Welcome back, {session.display_name}. Your account is active again, and your delete request was cancelled.</p>
        )}
        {active && (
          <Link to="/workout" className="active-workout">
            <span className="words"><strong>{active.name_snapshot}</strong><span className="small">In progress, {minutesSince(active.started_at)} min</span></span>
            <strong>Resume</strong>
          </Link>
        )}
        {showNext && (
          <section className="note up-next" aria-labelledby="up-next" aria-busy={!today}>
            <h2 id="up-next" className="muted small">Next workout</h2>
            <strong className="big">{today?.name ?? '\u00a0'}</strong>
            <p className="muted small">{!today ? '\u00a0' : next.data?.last_done_at ? `Last done ${onDay(next.data.last_done_at)}` : 'Not finished yet'}</p>
            <button className="button primary" aria-label={today ? `Start next workout, ${today.name}` : 'Start next workout'} onClick={() => today && start({ template_id: today.id })} disabled={busy || !today}>Start</button>
          </section>
        )}
        {!data && <Status problem={problem} reload={reload} />}
        {data && (
          <section>
            <div className="month">
              <h2 className="group">My templates</h2>
              {own.length > 1 && <button className="text-button" onClick={() => setOrdering(!ordering)}>{ordering ? 'Done' : 'Change order'}</button>}
            </div>
            {unsaved && <p role="alert">{unsaved}</p>}
            {ordering && own.length > 1 ? <OrderList templates={own} onMove={move} /> : own.length ? rows(own) : <p className="muted">{basic.length ? 'None yet. Make one, or copy a basic one.' : 'None yet. Make your first one.'}</p>}
            <Link to="/templates/new" state={{ from: '/' }} className="text-button"><Icon name="add" />New template</Link>
          </section>
        )}
        {basic.length > 0 && (
          <section>
            <h2 className="group">
              <button className="group-button" aria-expanded={showBasic} onClick={() => { keepBasicShown(!showBasic); setShowBasic(!showBasic) }}>
                Basic templates<Icon name="open" />
              </button>
            </h2>
            {showBasic && rows(basic)}
          </section>
        )}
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
              {data.template_type === 'sample' && <Link to={`/templates/${id}/copy`} state={{ from: pathname }} className="button">Copy</Link>}
              {!back && <button className="button primary" onClick={() => start({ template_id: id })} disabled={busy}>Start workout</button>}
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
              <button className="button primary" onClick={() => start({ template_id: id })} disabled={busy}>Start workout</button>
            </div>
          )}
        </>
      )}
    </section>
  )
}
