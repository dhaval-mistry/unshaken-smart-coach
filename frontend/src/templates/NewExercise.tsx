import { useState, type FormEvent } from 'react'
import { listBodyParts, listCategories, type Exercise } from '../api/templates'
import { Icon } from '../components/icons'
import { Status } from '../components/Status'
import { saveProblem, useLoad, useSession } from '../session'

const readChoices = async () => {
  const [categories, parts] = await Promise.all([listCategories(), listBodyParts()])
  return { categories, parts }
}

export function NewExercise({ onCancel, onCreated }: { onCancel: () => void; onCreated: (exercise: Exercise) => void }) {
  const { send } = useSession()
  const { data, problem: loadProblem, reload } = useLoad(readChoices, { stay: true })
  const [name, setName] = useState('')
  const [category, setCategory] = useState('')
  const [part, setPart] = useState('')
  const [kind, setKind] = useState<'reps' | 'duration'>('reps')
  const [busy, setBusy] = useState(false)
  const [problem, setProblem] = useState('')
  // Only a bodyweight exercise can be counted either way. The API decides the rest.
  const canChoose = data?.categories.find(({ id }) => String(id) === category)?.name === 'Bodyweight'

  async function save(event: FormEvent) {
    event.preventDefault()
    if (!name.trim()) return setProblem('Please enter a name.')
    if (!category) return setProblem('Please choose a type.')
    if (!part) return setProblem('Please choose a body part.')
    setBusy(true)
    setProblem('')
    try {
      onCreated(await send<Exercise>('/exercises', {
        method: 'POST',
        body: {
          name: name.trim(), category_id: Number(category), body_part_id: Number(part),
          ...(canChoose && { measurement_kind: kind }),
        },
      }))
    } catch (error) {
      setProblem(saveProblem(error))
      setBusy(false)
    }
  }

  return (
    <div className="page" inert={busy}>
      <div className="bar"><button className="text-button" onClick={onCancel}><Icon name="back" />Exercises</button></div>
      <h1>New exercise</h1>
      {!data && <Status problem={loadProblem} reload={reload} />}
      {data && (
        <form className="stack" onSubmit={save} noValidate>
          <label className="field">Name
            <input value={name} maxLength={200} autoComplete="off" onChange={(e) => setName(e.target.value)} />
          </label>
          <label className="field">Type
            <select value={category} onChange={(e) => setCategory(e.target.value)}>
              <option value="" disabled>Choose</option>
              {data.categories.map(({ id, name }) => <option key={id} value={id}>{name}</option>)}
            </select>
          </label>
          <label className="field">Body part
            <select value={part} onChange={(e) => setPart(e.target.value)}>
              <option value="" disabled>Choose</option>
              {data.parts.map(({ id, name }) => <option key={id} value={id}>{name}</option>)}
            </select>
          </label>
          {canChoose && (
            <fieldset>
              <legend>Count</legend>
              <label><input type="radio" name="kind" checked={kind === 'reps'} onChange={() => setKind('reps')} />Reps</label>
              <label><input type="radio" name="kind" checked={kind === 'duration'} onChange={() => setKind('duration')} />Time</label>
            </fieldset>
          )}
          {problem && <p role="alert">{problem}</p>}
          <button className="button primary" disabled={busy}>{busy ? 'Saving…' : 'Save exercise'}</button>
        </form>
      )}
    </div>
  )
}
