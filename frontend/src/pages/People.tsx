import { useState } from 'react'
import { Link } from 'react-router'
import { listPeople, type Person } from '../api/people'
import { Icon } from '../components/icons'
import { Status } from '../components/Status'
import { useLoad } from '../session'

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

/** Only for looking. The server refuses everyone but the owner. */
export function People() {
  const { data, problem, reload } = useLoad(listPeople)
  const [by, setBy] = useState<Sort>('joined')
  const [up, setUp] = useState(false)
  const people = data && sorted(data.items, by, up)
  return (
    <section className="page library">
      <div className="bar"><Link to="/profile" className="text-button"><Icon name="back" />Profile</Link></div>
      <h1>People</h1>
      {!people && <Status problem={problem} reload={reload} />}
      {people && (
        <>
          <p className="muted">{people.length} registered</p>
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
            {people.map((person, at) => (
              <li key={`${person.joined_at} ${person.email ?? at}`} className="row">
                <span className="words">
                  <strong>{person.display_name}{person.is_you && ' (you)'}</strong>
                  {person.email ? <span>{person.email}</span> : <span className="muted">Email shows after the next sign-in</span>}
                  <span className="muted small">
                    Joined {day(person.joined_at)}{person.last_sign_in_at && ` · Last sign-in ${day(person.last_sign_in_at)}`}
                  </span>
                </span>
              </li>
            ))}
          </ul>
        </>
      )}
    </section>
  )
}
