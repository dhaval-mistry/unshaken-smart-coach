import { useCallback, type FormEvent } from 'react'
import type { WeightUnit } from '../api/session'
import { readLast, type WorkoutEntry, type WorkoutSet } from '../api/workouts'
import { Icon } from '../components/icons'
import { Tile } from '../components/Tile'
import { useLoad } from '../session'
import { distanceUnit, type SetDraft } from '../templates/plan'
import { isDone, result, suggest } from './log'

type Field = 'weight' | 'reps' | 'minutes' | 'seconds' | 'distance'

/** The open exercise: log its sets, or take away what won't be done today. */
export function Sets({ entry, unit, typed, editing, onType, onLog, onAddSet, onRemoveSet, onRemove, onEdit }: {
  entry: WorkoutEntry
  unit: WeightUnit
  typed: Record<string, SetDraft>
  editing: boolean
  onType: (set: WorkoutSet, draft: SetDraft) => void
  onLog: (set: WorkoutSet, draft: SetDraft) => void
  onAddSet: () => void
  onRemoveSet: (set: WorkoutSet) => void
  onRemove: () => void
  onEdit: (editing: boolean) => void
}) {
  const kind = entry.measurement_kind_snapshot
  const undone = entry.sets.filter((set) => !isDone(set))
  return (
    <section className="doing" aria-label={entry.name_snapshot}>
      <div className="doing-title">
        <Tile name={entry.name_snapshot} />
        <div>
          <h2>{entry.name_snapshot}</h2>
          {entry.exercise_id && <LastTime key={entry.exercise_id} id={entry.exercise_id} unit={unit} />}
        </div>
      </div>
      <div className="sets">
        <ol>
          {entry.sets.map((set, index) => {
            const number = index + 1
            if (isDone(set)) {
              return (
                <li key={set.id}>
                  <span className="set-number" aria-hidden="true">{number}</span>
                  <strong className="result">{result(set, unit)}</strong>
                  <span className="log done" role="img" aria-label={`Set ${number} done`}><Icon name="check" /></span>
                </li>
              )
            }
            const draft = typed[set.id] ?? suggest(entry, set, unit)
            const box = (field: Field, label: string, words: string) => (
              <label className="number">
                <input
                  aria-label={`Set ${number} ${label}`}
                  inputMode={field === 'weight' || field === 'distance' ? 'decimal' : 'numeric'}
                  autoComplete="off"
                  maxLength={9}
                  value={draft[field]}
                  onChange={(e) => onType(set, { ...draft, [field]: e.target.value })}
                  onFocus={(e) => e.target.select()}
                />
                <span aria-hidden="true">{words}</span>
              </label>
            )
            const log = (event: FormEvent) => { event.preventDefault(); if (!editing) onLog(set, draft) }
            return (
              <li key={set.id}>
                <form onSubmit={log}>
                  <span className="set-number" aria-hidden="true">{number}</span>
                  {kind === 'reps'
                    ? <>{box('weight', `weight in ${draft.weightUnit}`, draft.weightUnit)}{box('reps', 'reps', 'reps')}</>
                    : <>{box('minutes', 'minutes', 'min')}{box('seconds', 'seconds', 'sec')}</>}
                  {kind === 'duration_distance' && box('distance', `distance in ${distanceUnit(unit)}`, distanceUnit(unit))}
                  {editing
                    ? <button type="button" key="remove" className="log drop" aria-label={`Remove set ${number}`} onClick={() => onRemoveSet(set)}><Icon name="remove" /></button>
                    : <button key="log" className="log" aria-label={`Log set ${number}`}><Icon name="check" /></button>}
                </form>
              </li>
            )
          })}
        </ol>
        <div className="actions">
          {editing && undone.length > 0 ? (
            <>
              {undone.length === entry.sets.length && <button className="text-button danger" onClick={onRemove}>Remove exercise</button>}
              <button className="text-button end" onClick={() => onEdit(false)}>Back</button>
            </>
          ) : (
            <>
              <button className="text-button" onClick={onAddSet}>Add set</button>
              {undone.length > 0 && <button className="text-button quiet" onClick={() => onEdit(true)}>Not doing it all today?</button>}
            </>
          )}
        </div>
      </div>
    </section>
  )
}

/** Only a help. If it can't load, the workout goes on without it. */
function LastTime({ id, unit }: { id: string; unit: WeightUnit }) {
  const { data } = useLoad(useCallback(() => readLast(id), [id]), { stay: true })
  return data ? <p className="muted small">Last time {result(data, unit)}</p> : null
}
