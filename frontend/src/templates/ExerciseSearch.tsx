import { useCallback, useEffect, useState, type ReactNode } from 'react'
import { findExercises, listBodyParts, type Choice, type Exercise } from '../api/templates'
import { Icon } from '../components/icons'
import { Status } from '../components/Status'
import { Tile } from '../components/Tile'
import { usePages } from '../components/usePages'
import { useLoad } from '../session'

type Show = {
  /** Wraps the picture and words of one exercise in a button or a link. */
  row: (exercise: Exercise, words: ReactNode) => ReactNode
  /** Shown before the list, even when the list was loaded before they were made. */
  first?: Exercise[]
}

/** The search box and the list under it. */
export function ExerciseSearch({ start = '', onSearch, ...show }: Show & { start?: string; onSearch?: (search: string) => void }) {
  const [text, setText] = useState(start)
  const [search, setSearch] = useState(start)
  const parts = useLoad(listBodyParts, { stay: true }).data
  useEffect(() => {
    const next = text.trim()
    if (next === search) return
    const wait = setTimeout(() => { setSearch(next); onSearch?.(next) }, 250)
    return () => clearTimeout(wait)
  }, [text, search, onSearch])

  return (
    <>
      <div className="searching">
        <Icon name="search" />
        <input type="search" className="search" aria-label="Search exercises" placeholder="Search" maxLength={100}
          value={text} onChange={(e) => setText(e.target.value)} />
      </div>
      <Results key={search} search={search} parts={parts} {...show} />
    </>
  )
}

function Results({ search, parts, row, first: shownFirst = [] }: Show & { search: string; parts?: Choice[] }) {
  const { items: found, more, problem, reload } = usePages(useCallback((cursor) => findExercises(search, cursor), [search]), { stay: true })
  if (!found) return <Status problem={problem} reload={reload} />
  const items = search ? found : [...shownFirst.filter((one) => !found.some(({ id }) => id === one.id)), ...found]
  if (!items.length) {
    return <p className="muted">{search ? `Nothing found for "${search}".` : 'No exercises yet. Make your first one.'}</p>
  }
  return (
    <>
      <ul className="rows">
        {items.map((exercise) => {
          const part = parts?.find(({ id }) => id === exercise.body_part_id)?.name
          const about = [part !== 'None' && part, exercise.source_type === 'custom' && 'yours'].filter(Boolean).join(', ')
          return (
            <li key={exercise.id}>
              {row(exercise, (
                <>
                  <Tile name={exercise.name} picture={exercise.picture} />
                  <span className="words"><strong>{exercise.name}</strong><span className="muted small">{about}</span></span>
                </>
              ))}
            </li>
          )
        })}
      </ul>
      {more}
    </>
  )
}
