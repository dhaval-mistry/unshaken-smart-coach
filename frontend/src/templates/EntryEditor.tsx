import type { WeightUnit } from '../api/session'
import { Icon } from '../components/icons'
import { Tile } from '../components/Tile'
import { clock, copySet, count, distanceUnit, type EntryDraft, type SetDraft } from './plan'

const RESTS = [0, 30, 45, 60, 90, 120, 150, 180, 240, 300, 600]

/** One exercise in the editor. It opens to show its sets. */
export function EntryEditor({ entry, unit, open, onToggle, onChange, onRemove, onMoveUp }: {
  entry: EntryDraft
  unit: WeightUnit
  open: boolean
  onToggle: () => void
  onChange: (entry: EntryDraft) => void
  onRemove: () => void
  onMoveUp?: () => void
}) {
  const edit = (key: number, change: Partial<SetDraft>) =>
    onChange({ ...entry, sets: entry.sets.map((set) => (set.key === key ? { ...set, ...change } : set)) })
  const rests = entry.rest === null || RESTS.includes(entry.rest) ? RESTS : [...RESTS, entry.rest].sort((a, b) => a - b)

  return (
    <li className="entry">
      <button className="row" aria-expanded={open} onClick={onToggle}>
        <Tile name={entry.name} picture={entry.picture} />
        <span className="words">
          <strong>{entry.name}</strong>
          <span className="muted small">{count(entry.sets.length, 'set')}</span>
        </span>
        <Icon name="open" />
      </button>
      {open && (
        <div className="sets">
          <ol>
            {entry.sets.map((set, index) => {
              const number = (field: 'weight' | 'reps' | 'minutes' | 'seconds' | 'distance', label: string, words: string) => (
                <label className="number">
                  <input
                    aria-label={`Set ${index + 1} ${label}`}
                    inputMode={field === 'weight' || field === 'distance' ? 'decimal' : 'numeric'}
                    autoComplete="off"
                    maxLength={9}
                    value={set[field]}
                    onChange={(e) => edit(set.key, { [field]: e.target.value })}
                    onFocus={(e) => e.target.select()}
                  />
                  <span aria-hidden="true">{words}</span>
                </label>
              )
              return (
                <li key={set.key}>
                  <span className="set-number" aria-hidden="true">{index + 1}</span>
                  {entry.kind === 'reps' ? (
                    <>{number('weight', `weight in ${set.weightUnit}`, set.weightUnit)}{number('reps', 'reps', 'reps')}</>
                  ) : (
                    <>{entry.kind === 'duration_distance' && number('minutes', 'minutes', 'min')}{number('seconds', 'seconds', 'sec')}</>
                  )}
                  {entry.kind === 'duration_distance' && number('distance', `distance in ${distanceUnit(unit)}`, distanceUnit(unit))}
                  {entry.sets.length > 1 && (
                    <button className="icon-button" aria-label={`Remove set ${index + 1}`}
                      onClick={() => onChange({ ...entry, sets: entry.sets.filter((other) => other.key !== set.key) })}>
                      <Icon name="remove" />
                    </button>
                  )}
                </li>
              )
            })}
          </ol>
          <div className="actions">
            <button className="text-button" disabled={entry.sets.length >= 100}
              onClick={() => onChange({ ...entry, sets: [...entry.sets, copySet(entry.sets.at(-1)!)] })}>Add set</button>
            <label className="rest">Rest
              <select value={entry.rest ?? ''} onChange={(e) => onChange({ ...entry, rest: Number(e.target.value) })}>
                {entry.rest === null && <option value="" disabled>Mixed</option>}
                {rests.map((rest) => <option key={rest} value={rest}>{rest ? clock(rest) : 'None'}</option>)}
              </select>
            </label>
          </div>
          <div className="actions">
            <button className="text-button danger" onClick={onRemove}>Remove exercise</button>
            {onMoveUp && <button className="text-button" onClick={onMoveUp}>Move up</button>}
          </div>
        </div>
      )}
    </li>
  )
}
