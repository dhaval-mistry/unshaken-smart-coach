import type { Exercise } from '../api/templates'
import { Icon } from '../components/icons'
import { ExerciseSearch } from './ExerciseSearch'
import { count } from './plan'

/** Search, tap the ones you want, then add them together. */
export function ExercisePicker({ picked, onPick, onCancel, onNew, onDone }: {
  picked: Exercise[]
  onPick: (exercises: Exercise[]) => void
  onCancel: () => void
  onNew: () => void
  onDone: () => void
}) {
  return (
    <div className="page">
      <div className="bar">
        <button className="text-button" onClick={onCancel}>Cancel</button>
        <button className="text-button" onClick={onNew}><Icon name="add" />New exercise</button>
      </div>
      <h1>Add exercises</h1>
      <ExerciseSearch first={picked} row={(exercise, words) => {
        const on = picked.some(({ id }) => id === exercise.id)
        return (
          <button className="row" aria-pressed={on}
            onClick={() => onPick(on ? picked.filter(({ id }) => id !== exercise.id) : [...picked, exercise])}>
            {words}
            <span className={on ? 'mark on' : 'mark'}><Icon name={on ? 'check' : 'add'} /></span>
          </button>
        )
      }} />
      {picked.length > 0 && (
        <div className="footer"><button className="button primary" onClick={onDone}>Add {count(picked.length, 'exercise')}</button></div>
      )}
    </div>
  )
}
