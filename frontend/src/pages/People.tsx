import { useState } from 'react'
import { Link, useNavigate, useParams } from 'react-router'
import { ApiError } from '../api/client'
import { listPeople, type Person } from '../api/people'
import { Ask } from '../components/Ask'
import { Icon } from '../components/icons'
import { Status } from '../components/Status'
import { saveProblem, useLoad, useSession } from '../session'

const SORTS = {
  joined: { name: 'Join date', up: 'Oldest first', down: 'Newest first', value: (person: Person) => person.joined_at },
  seen: { name: 'Last sign-in', up: 'Oldest first', down: 'Newest first', value: (person: Person) => person.last_sign_in_at ?? '' },
  name: { name: 'Name', up: 'A to Z', down: 'Z to A', value: (person: Person) => person.display_name },
}
type Sort = keyof typeof SORTS

const time = (at: string) => (at ? Date.parse(at) : 0)

function sorted(people: Person[], by: Sort, up: boolean) {
  const { value } = SORTS[by]
  const compare = (a: Person, b: Person) =>
    by === 'name' ? value(a).localeCompare(value(b), undefined, { sensitivity: 'base' }) : time(value(a)) - time(value(b))
  return [...people].sort((a, b) => (up ? compare(a, b) : compare(b, a)))
}

const day = (at: string) => new Date(at).toLocaleDateString(undefined, { month: 'short', day: 'numeric', year: 'numeric' })

/** The button on the owner's profile, with the total. */
export function PeopleLink() {
  const { data } = useLoad(listPeople)
  return (
    <Link to="/people" className="button people-link">
      People{' '}
      <span className="muted">{data && `${data.items.length} registered`}<Icon name="next" /></span>
    </Link>
  )
}

/** The list, or one person. The server refuses everyone but the owner. */
export function People() {
  const { id } = useParams()
  const navigate = useNavigate()
  const { data, problem, reload } = useLoad(listPeople)
  // Kept here, so Back from a person returns to the same list.
  const [search, setSearch] = useState('')
  const [onlyAsked, setOnlyAsked] = useState(false)
  const [notice, setNotice] = useState('')
  const [by, setBy] = useState<Sort>('joined')
  const [up, setUp] = useState(false)
  const asked = data?.items.filter((person) => person.deletion_requested_at).length ?? 0
  const words = search.trim().toLowerCase()
  const people = data && sorted(data.items, by, up).filter((person) =>
    (!onlyAsked || !asked || person.deletion_requested_at)
    && `${person.display_name}\n${person.email ?? ''}`.toLowerCase().includes(words))

  if (id) {
    const person = data?.items.find((one) => one.id === id)
    return (
      <section className="page library">
        <div className="bar"><Link to="/people" className="text-button" onClick={() => setNotice('')}><Icon name="back" />People</Link></div>
        {notice && <p role="alert">{notice}</p>}
        {!data && <Status problem={problem} reload={reload} />}
        {data && !person && <p role="alert">This person isn't here any more.</p>}
        {person && (
          <OnePerson
            key={person.id}
            person={person}
            onChanged={() => { setNotice('Something changed for this person, so nothing was deleted. Look again before you delete.'); reload() }}
            onDeleted={() => { setNotice(`${person.display_name} was deleted.`); reload(); void navigate('/people', { replace: true }) }}
          />
        )}
      </section>
    )
  }
  return (
    <section className="page library">
      <div className="bar"><Link to="/profile" className="text-button"><Icon name="back" />Profile</Link></div>
      <h1>People</h1>
      {notice && <p role="status" className="note">{notice}</p>}
      {!people && <Status problem={problem} reload={reload} />}
      {people && (
        <>
          <p className="muted">{data.items.length} registered</p>
          <div className="searching">
            <Icon name="search" />
            <input type="search" className="search" aria-label="Search name or email" placeholder="Search name or email" value={search} onChange={(e) => setSearch(e.target.value)} />
          </div>
          {asked > 0 && (
            <button className={onlyAsked ? 'pill asked primary' : 'pill asked'} aria-pressed={onlyAsked} onClick={() => setOnlyAsked(!onlyAsked)}>
              Asked to delete: {asked}
            </button>
          )}
          <div className="sorting">
            <label className="field">Sort by
              {/* Names start at A, dates start with the newest. */}
              <select value={by} onChange={(e) => { setBy(e.target.value as Sort); setUp(e.target.value === 'name') }}>
                {Object.entries(SORTS).map(([key, { name }]) => <option key={key} value={key}>{name}</option>)}
              </select>
            </label>
            <button className="button" onClick={() => setUp(!up)}>{up ? SORTS[by].up : SORTS[by].down}</button>
          </div>
          <ul className="rows">
            {people.map((person) => (
              <li key={person.id}>
                <Link to={`/people/${person.id}`} className="row" onClick={() => setNotice('')}>
                  <span className="words">
                    <strong>{person.display_name}{person.is_you && ' (you)'}</strong>
                    {person.email ? <span>{person.email}</span> : <span className="muted">Email shows after the next sign-in</span>}
                    <span className="muted small">
                      Joined {day(person.joined_at)}{person.last_sign_in_at && ` · Last sign-in ${day(person.last_sign_in_at)}`}
                    </span>
                    {person.deletion_requested_at && <span className="small asked-on">Asked to delete {day(person.deletion_requested_at)}</span>}
                  </span>
                  <Icon name="next" />
                </Link>
              </li>
            ))}
          </ul>
          {!people.length && <p className="muted">Nobody found.</p>}
        </>
      )}
    </section>
  )
}

function OnePerson({ person, onChanged, onDeleted }: { person: Person; onChanged: () => void; onDeleted: () => void }) {
  const { send } = useSession()
  const [asking, setAsking] = useState(false)
  const [busy, setBusy] = useState(false)
  const [problem, setProblem] = useState('')
  const asked = person.deletion_requested_at
  const email = person.email ?? 'No email yet'

  async function remove() {
    setBusy(true)
    setProblem('')
    try {
      // The server deletes only if this is still what it knows.
      await send(`/people/${person.id}/delete`, { method: 'POST', body: { deletion_requested_at: asked } })
      onDeleted()
    } catch (error) {
      if (error instanceof ApiError && error.status === 409) return onChanged()
      // An earlier try worked, but its answer was lost.
      if (error instanceof ApiError && error.status === 404) return onDeleted()
      setProblem(saveProblem(error, "That didn't work. Please try again."))
      setBusy(false)
    }
  }

  return (
    <>
      <div>
        <h1>{person.display_name}{person.is_you && ' (you)'}</h1>
        <p className="muted">{email}</p>
      </div>
      <dl className="facts">
        {asked && <div className="asked-on"><dt>Asked to delete</dt><dd>{day(asked)}</dd></div>}
        <div><dt>Joined</dt><dd>{day(person.joined_at)}</dd></div>
        <div><dt>Last sign-in</dt><dd>{person.last_sign_in_at ? day(person.last_sign_in_at) : 'Not known'}</dd></div>
      </dl>
      {!person.is_you && <button className="button danger" onClick={() => { setProblem(''); setAsking(true) }}>Delete forever</button>}
      {asking && (
        <Ask
          title={`Delete ${person.display_name} forever?`}
          note={`${email}. ${asked ? '' : 'They did not ask for this in the app. '}This removes their account, workouts, templates, own exercises and body numbers. You can't undo it.`}
          yes="Delete forever" no="Cancel" busy={busy} problem={problem} onYes={remove} onNo={() => setAsking(false)}
        />
      )}
    </>
  )
}
