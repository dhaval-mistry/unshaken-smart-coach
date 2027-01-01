import type { Exercise } from '../api/templates'
import { Icon } from '../components/icons'
import { ExerciseSearch } from './ExerciseSearch'
import { count } from './plan'

/** Search, select with the plus, then add them together. The picture or name opens the details. */
export function ExercisePicker({ picked, onPick, onLook, onCancel, onNew, onDone }: {
  picked: Exercise[]
  onPick: (exercise: Exercise) => void
  onLook: (exercise: Exercise) => void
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
          <div className="pickable">
            <button className="row" aria-label={`${exercise.name}, details`} onClick={() => onLook(exercise)}>{words}</button>
            <button className="pick" aria-label={`Select ${exercise.name}`} aria-pressed={on} onClick={() => onPick(exercise)}>
              <span className={on ? 'mark on' : 'mark'}><Icon name={on ? 'check' : 'add'} /></span>
            </button>
          </div>
        )
      }} />
      {picked.length > 0 && (
        <div className="footer"><button className="button primary" onClick={onDone}>Add {count(picked.length, 'exercise')}</button></div>
      )}
    </div>
  )
}
