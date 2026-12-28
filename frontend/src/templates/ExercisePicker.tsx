import { useCallback, useEffect, useState } from 'react'
import { ApiError } from '../api/client'
import { findExercises, listBodyParts, type Choice, type Exercise } from '../api/templates'
import { Icon } from '../components/icons'
import { Status } from '../components/Status'
import { Tile } from '../components/Tile'
import { useLoad } from '../session'
import { count } from './plan'

/** Search, tap the ones you want, then add them together. */
export function ExercisePicker({ picked, onPick, onCancel, onNew, onDone }: {
  picked: Exercise[]
  onPick: (exercises: Exercise[]) => void
  onCancel: () => void
  onNew: () => void
  onDone: () => void
}) {
  const [text, setText] = useState('')
  const [search, setSearch] = useState('')
  const parts = useLoad(listBodyParts, { stay: true }).data
  useEffect(() => {
    const wait = setTimeout(() => setSearch(text.trim()), 250)
    return () => clearTimeout(wait)
  }, [text])

  return (
    <div className="page">
      <div className="bar">
        <button className="text-button" onClick={onCancel}>Cancel</button>
        <button className="text-button" onClick={onNew}><Icon name="add" />New exercise</button>
      </div>
      <h1>Add exercises</h1>
      <input type="search" className="search" aria-label="Search exercises" placeholder="Search" maxLength={100}
        value={text} onChange={(e) => setText(e.target.value)} />
      <Results key={search} search={search} parts={parts} picked={picked} onPick={onPick} />
      {picked.length > 0 && (
        <div className="footer"><button className="button primary" onClick={onDone}>Add {count(picked.length, 'exercise')}</button></div>
      )}
    </div>
  )
}

function Results({ search, parts, picked, onPick }: {
  search: string
  parts?: Choice[]
  picked: Exercise[]
  onPick: (exercises: Exercise[]) => void
}) {
  const first = useLoad(useCallback(() => findExercises(search), [search]), { stay: true })
  const [more, setMore] = useState<{ items: Exercise[]; next_cursor: string | null }>()
  const [busy, setBusy] = useState(false)
  const [problem, setProblem] = useState('')

  if (!first.data) return <Status problem={first.problem} reload={first.reload} />
  const found = [...first.data.items, ...(more?.items ?? [])]
  // One just created stays in view even when the list was loaded before it.
  const items = search ? found : [...picked.filter((one) => !found.some(({ id }) => id === one.id)), ...found]
  const next = more ? more.next_cursor : first.data.next_cursor

  async function showMore() {
    setBusy(true)
    setProblem('')
    try {
      const page = await findExercises(search, next)
      setMore((old) => ({ items: [...(old?.items ?? []), ...page.items], next_cursor: page.next_cursor }))
    } catch (error) {
      const offline = error instanceof ApiError && error.status === 0
      setProblem(offline ? "Can't connect. Check your internet, then try again." : "That didn't load. Please try again.")
    }
    setBusy(false)
  }

  if (!items.length) {
    return <p className="muted">{search ? `Nothing found for "${search}".` : 'No exercises yet. Make your first one.'}</p>
  }
  return (
    <>
      <ul className="rows">
        {items.map((exercise) => {
          const on = picked.some(({ id }) => id === exercise.id)
          const part = parts?.find(({ id }) => id === exercise.body_part_id)?.name
          const words = [part !== 'None' && part, exercise.source_type === 'custom' && 'yours'].filter(Boolean).join(', ')
          return (
            <li key={exercise.id}>
              <button className="row" aria-pressed={on}
                onClick={() => onPick(on ? picked.filter(({ id }) => id !== exercise.id) : [...picked, exercise])}>
                <Tile name={exercise.name} />
                <span className="words"><strong>{exercise.name}</strong><span className="muted small">{words}</span></span>
                <span className={on ? 'mark on' : 'mark'}><Icon name={on ? 'check' : 'add'} /></span>
              </button>
            </li>
          )
        })}
      </ul>
      {problem && <p role="alert">{problem}</p>}
      {next && <button className="button" onClick={showMore} disabled={busy}>{busy ? 'Loading…' : 'Show more'}</button>}
    </>
  )
}
