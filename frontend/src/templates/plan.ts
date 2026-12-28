/** Turns a saved template into text the editor can change, and back again. */
import type { WeightUnit } from '../api/session'
import type { Entry, Exercise, Kind, NewPlan, Target } from '../api/templates'

/** The API accepts up to 10 minutes. Older plans can hold more. */
export const MAX_REST = 600
const METERS = { lb: 1609.344, kg: 1000 }
export const distanceUnit = (unit: WeightUnit) => (unit === 'lb' ? 'mi' : 'km')

/** One set as typed. `saved` keeps exact values the screen rounds or does not show. */
export type SetDraft = {
  key: number
  weight: string
  weightUnit: WeightUnit
  reps: string
  minutes: string
  seconds: string
  distance: string
  saved?: Target
}
export type EntryDraft = {
  key: number
  exerciseId: string
  name: string
  picture?: string | null
  kind: Kind
  /** Seconds, or null while saved sets have different rests. */
  rest: number | null
  sets: SetDraft[]
}
export type Draft = { name: string; entries: EntryDraft[] }

let lastKey = 0
const nextKey = () => ++lastKey

const plain = (value: string | number) => String(Number(value))
export const showDistance = (meters: string, unit: WeightUnit) => String(Math.round((Number(meters) / METERS[unit]) * 100) / 100)

export const emptySet = (unit: WeightUnit): SetDraft =>
  ({ key: nextKey(), weight: '', weightUnit: unit, reps: '', minutes: '', seconds: '', distance: '' })

export const newEntry = (exercise: Exercise, unit: WeightUnit): EntryDraft => ({
  key: nextKey(),
  exerciseId: exercise.id,
  name: exercise.name,
  picture: exercise.picture,
  kind: exercise.measurement_kind,
  rest: 120,
  sets: [emptySet(unit)],
})

/** The next set usually matches the last one. */
export const copySet = (set: SetDraft): SetDraft => ({ ...set, key: nextKey() })

/** Seconds only. Older sets with a distance keep minutes too. */
function typedTime({ target_duration_seconds: time, target_distance_meters: distance }: Target) {
  if (time === null) return { minutes: '', seconds: '' }
  if (distance === null) return { minutes: '', seconds: String(time) }
  return { minutes: String(Math.floor(time / 60)), seconds: String(time % 60).padStart(2, '0') }
}

export const setDraft = (set: Target, unit: WeightUnit): SetDraft => ({
  key: nextKey(),
  weight: set.suggested_weight === null ? '' : plain(set.suggested_weight),
  weightUnit: set.weight_unit ?? unit,
  reps: set.target_reps === null ? '' : String(set.target_reps),
  ...typedTime(set),
  distance: set.target_distance_meters === null ? '' : showDistance(set.target_distance_meters, unit),
  saved: set,
})

export function toDraft(name: string, exercises: Entry[], unit: WeightUnit): Draft {
  return {
    name,
    entries: exercises.map((entry) => ({
      key: nextKey(),
      exerciseId: entry.exercise_id,
      name: entry.name,
      picture: entry.picture,
      kind: entry.measurement_kind,
      rest: entry.sets.every((set) => set.rest_seconds === entry.sets[0]!.rest_seconds) ? Math.min(entry.sets[0]!.rest_seconds, MAX_REST) : null,
      sets: entry.sets.map((set) => setDraft(set, unit)),
    })),
  }
}

/** A problem to show, and the exercise it is about. */
export class PlanProblem extends Error {
  constructor(message: string, readonly entryKey?: number) {
    super(message)
  }
}

/** "2,5" means 2.5. "1,000" could mean two things, so it is left as it is and refused. */
const decimal = (text: string) => text.trim().replace(/,(?=\d{1,2}$)/, '.')
const isDecimal = (text: string) => /^(\d{1,7}(\.\d{0,3})?|\.\d{1,3})$/.test(text)
const isWhole = (text: string) => /^\d{1,9}$/.test(text.trim())

/** Reads one typed set. `fail` gets plain words when something is missing. */
export function readSet(kind: Kind, set: SetDraft, number: number, unit: WeightUnit, fail: (words: string) => never): Target {
  const target: Target = {
    set_number: number,
    target_reps: null,
    target_duration_seconds: null,
    target_distance_meters: null,
    suggested_weight: null,
    weight_unit: null,
    rest_seconds: Math.min(set.saved?.rest_seconds ?? 120, MAX_REST),
  }
  if (kind === 'reps') {
    if (!isWhole(set.reps) || Number(set.reps) === 0) fail(`add reps to set ${number}.`)
    target.target_reps = Number(set.reps)
    const weight = decimal(set.weight)
    if (weight) {
      if (!isDecimal(weight)) fail(`check the weight in set ${number}.`)
      target.suggested_weight = plain(weight)
      target.weight_unit = set.weightUnit
    }
    return target
  }
  const minutes = set.minutes.trim() || '0'
  const seconds = set.seconds.trim() || '0'
  const time = isWhole(minutes) && isWhole(seconds) ? Number(minutes) * 60 + Number(seconds) : 0
  if (!time) fail(`add ${kind === 'duration' ? 'seconds' : 'a time'} to set ${number}.`)
  target.target_duration_seconds = time
  if (set.saved?.suggested_weight != null) {
    target.suggested_weight = set.saved.suggested_weight
    target.weight_unit = set.saved.weight_unit
  }
  if (kind === 'duration_distance') {
    const distance = decimal(set.distance)
    const saved = set.saved?.target_distance_meters
    if (saved != null && distance === showDistance(saved, unit)) target.target_distance_meters = saved
    else {
      const meters = isDecimal(distance) ? Math.round(Number(distance) * METERS[unit] * 1000) / 1000 : 0
      if (!meters) fail(`add a distance to set ${number}.`)
      target.target_distance_meters = String(meters)
    }
  }
  return target
}

/** Checks what was typed. Throws a PlanProblem in plain words when something is missing. */
export function toPlan(draft: Draft, unit: WeightUnit): NewPlan {
  const name = draft.name.trim()
  if (!name) throw new PlanProblem('Give your template a name.')
  if (!draft.entries.length) throw new PlanProblem('Add at least one exercise.')
  if (draft.entries.length > 100) throw new PlanProblem('A template can hold up to 100 exercises.')
  return {
    name,
    exercises: draft.entries.map((entry, index) => {
      const fail = (words: string): never => { throw new PlanProblem(`${entry.name}: ${words}`, entry.key) }
      return {
        exercise_id: entry.exerciseId,
        position: index + 1,
        sets: entry.sets.map((set, at) => {
          const target = readSet(entry.kind, set, at + 1, unit, fail)
          return entry.rest === null ? target : { ...target, rest_seconds: Math.min(entry.rest, MAX_REST) }
        }),
      }
    }),
  }
}

/** True when the person changed something worth keeping. Row keys do not count. */
export const isChanged = (a: Draft, b: Draft) => comparable(a) !== comparable(b)
const comparable = (draft: Draft) => JSON.stringify(draft, (key, value) => (key === 'key' || key === 'saved' ? undefined : value))

export const clock = (seconds: number) => `${Math.floor(seconds / 60)}:${String(seconds % 60).padStart(2, '0')}`
export const count = (total: number, word: string) => `${total} ${word}${total === 1 ? '' : 's'}`

/** "8", or "8 to 12" when the sets differ. */
function range(values: number[], show: (value: number) => string = String) {
  const low = Math.min(...values)
  const high = Math.max(...values)
  return low === high ? show(low) : `${show(low)} to ${show(high)}`
}

/** For example "3 sets of 12 reps, 30 lb". */
export function summary({ sets }: Entry, unit: WeightUnit) {
  const pick = (read: (set: Target) => string | number | null) =>
    sets.map(read).filter((value) => value !== null).map(Number)
  const parts: string[] = []
  const reps = pick((set) => set.target_reps)
  const times = pick((set) => set.target_duration_seconds)
  const distances = pick((set) => set.target_distance_meters && showDistance(set.target_distance_meters, unit))
  const weights = pick((set) => set.suggested_weight)
  const units = new Set(sets.map((set) => set.weight_unit).filter(Boolean))
  if (reps.length) parts.push(`${range(reps)} ${Math.max(...reps) === 1 ? 'rep' : 'reps'}`)
  if (times.length) parts.push(Math.max(...times) < 60 ? `${range(times)} sec` : `${range(times, clock)} min`)
  if (distances.length) parts.push(`${range(distances)} ${distanceUnit(unit)}`)
  if (weights.length && units.size === 1) parts.push(`${range(weights)} ${[...units][0]}`)
  return `${count(sets.length, 'set')} of ${parts.join(', ')}`
}
