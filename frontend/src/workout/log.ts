/** The small rules behind a workout: what to show, what to send. */
import type { WeightUnit } from '../api/session'
import type { Kind, NewPlan, Target, Template } from '../api/templates'
import type { Did, PastWorkout, TotalWeight, Workout, WorkoutEntry, WorkoutSet } from '../api/workouts'
import { clock, count, distanceUnit, emptySet, MAX_REST, setDraft, showDistance, type SetDraft } from '../templates/plan'

const text = (value: string | number | null) => (value === null ? null : String(value))
export const isDone = (set: WorkoutSet) => set.status === 'completed'
export const allSets = (workout: Workout) => workout.exercises.flatMap((entry) => entry.sets)

const planned = (set: WorkoutSet): Target => ({
  set_number: set.set_number,
  target_reps: set.target_reps_snapshot,
  target_duration_seconds: set.target_duration_seconds_snapshot,
  target_distance_meters: text(set.target_distance_meters_snapshot),
  suggested_weight: text(set.suggested_weight_snapshot),
  weight_unit: set.suggested_weight_unit_snapshot,
  rest_seconds: set.rest_seconds,
})
const done = (set: WorkoutSet): Target => ({
  set_number: set.set_number,
  target_reps: set.actual_reps,
  target_duration_seconds: set.actual_duration_seconds,
  target_distance_meters: text(set.actual_distance_meters),
  suggested_weight: text(set.actual_weight),
  weight_unit: set.weight_unit,
  rest_seconds: set.rest_seconds,
})

/** Fills the boxes with the plan. A set without a plan copies the one before it. */
export function suggest(entry: WorkoutEntry, set: WorkoutSet, unit: WeightUnit): SetDraft {
  if (set.target_reps_snapshot !== null || set.target_duration_seconds_snapshot !== null) return setDraft(planned(set), unit)
  const before = entry.sets.filter((other) => isDone(other) && other.set_number < set.set_number).at(-1)
  return before ? setDraft(done(before), unit) : emptySet(unit)
}

/** Weight belongs to sets counted in reps, the only ones that show it. */
export const toDid = (kind: Kind, typed: Target): Did => ({
  actual_reps: typed.target_reps,
  actual_duration_seconds: typed.target_duration_seconds,
  actual_distance_meters: typed.target_distance_meters,
  actual_weight: kind === 'reps' ? typed.suggested_weight : null,
  weight_unit: kind === 'reps' ? typed.weight_unit : null,
})

/** For example "30 lb × 12", "20 reps", "45 sec" or "3.1 mi in 25:00". */
export function result(did: Did, unit: WeightUnit) {
  const seconds = did.actual_duration_seconds
  if (seconds !== null) {
    if (did.actual_distance_meters !== null) return `${showDistance(String(did.actual_distance_meters), unit)} ${distanceUnit(unit)} in ${clock(seconds)}`
    return seconds < 60 ? `${seconds} sec` : `${clock(seconds)} min`
  }
  if (did.actual_weight !== null) return `${Number(did.actual_weight)} ${did.weight_unit} × ${did.actual_reps}`
  return `${did.actual_reps} ${did.actual_reps === 1 ? 'rep' : 'reps'}`
}

/** The saved template with today's numbers. What was not done today keeps its old numbers. */
export function withToday(template: Template, workout: Workout): NewPlan {
  return {
    name: template.name,
    exercises: template.exercises.map((entry) => {
      const today = workout.exercises.find((one) => one.position === entry.position
        && one.exercise_id === entry.exercise_id && one.measurement_kind_snapshot === entry.measurement_kind)
      return {
        exercise_id: entry.exercise_id,
        position: entry.position,
        sets: entry.sets.map((set) => {
          const rest_seconds = Math.min(set.rest_seconds, MAX_REST)
          const did = today?.sets.find((one) => isDone(one) && one.set_number === set.set_number)
          if (!did) return { ...set, rest_seconds }
          const now = { ...done(did), rest_seconds }
          return entry.measurement_kind === 'reps' ? now : { ...now, suggested_weight: set.suggested_weight, weight_unit: set.weight_unit }
        }),
      }
    }),
  }
}

export type RestTime = { from: number; seconds: number }
const REST = 'unshaken-rest'
/** Remembers on this device when a rest began. 0 means it was skipped. */
export function keepRest(set: string, from: number) {
  try {
    localStorage.setItem(REST, JSON.stringify({ set, from }))
  } catch {
    // Private windows can refuse. Then the time from the API is used.
  }
}
function keptRest(set: string): number | undefined {
  try {
    const kept = JSON.parse(localStorage.getItem(REST) ?? '{}')
    return kept.set === set && typeof kept.from === 'number' ? kept.from : undefined
  } catch {
    return undefined
  }
}
const lastRested = (workout: Workout) => allSets(workout).filter((set) => isDone(set) && set.rest_started_at)
  .sort((a, b) => Date.parse(a.rest_started_at!) - Date.parse(b.rest_started_at!)).at(-1)

export function skipRest(workout: Workout) {
  const last = lastRested(workout)
  if (last) keepRest(last.id, 0)
}

/** The rest still running when the app opens again. */
export function runningRest(workout: Workout): RestTime | undefined {
  const last = lastRested(workout)
  if (!last || allSets(workout).every(isDone)) return undefined
  // The API's clock can differ from this device's, so prefer the time noted here.
  const from = Math.min(keptRest(last.id) ?? Date.parse(last.rest_started_at!), Date.now())
  return Date.now() - from < last.rest_seconds * 1000 ? { from, seconds: last.rest_seconds } : undefined
}

export function partOfDay(hour: number) {
  return `${hour < 12 ? 'Morning' : hour < 17 ? 'Afternoon' : 'Evening'} workout`
}
export const minutesSince = (start: string, end = Date.now()) => Math.max(0, Math.floor((end - Date.parse(start)) / 60000))

/** For example "Today, 8:35 AM" or "Fri, Dec 25, 8:35 AM". */
export function when(time: string) {
  const start = new Date(time)
  const now = new Date()
  const yesterday = new Date(now.getFullYear(), now.getMonth(), now.getDate() - 1)
  const day = start.toDateString() === now.toDateString() ? 'Today'
    : start.toDateString() === yesterday.toDateString() ? 'Yesterday'
      : start.toLocaleDateString('en-US', {
        weekday: 'short', month: 'short', day: 'numeric', year: start.getFullYear() === now.getFullYear() ? undefined : 'numeric',
      })
  return `${day}, ${start.toLocaleTimeString('en-US', { hour: 'numeric', minute: '2-digit' })}`
}

/** For example "48 min" or "1 h 5 min". */
export function lasted({ started_at, finished_at }: { started_at: string; finished_at: string }) {
  const minutes = minutesSince(started_at, Date.parse(finished_at))
  return minutes < 60 ? `${minutes} min` : `${Math.floor(minutes / 60)} h ${minutes % 60} min`
}

const weights = (total: TotalWeight) =>
  total.map(({ weight, unit }) => `${Number(weight).toLocaleString('en-US', { maximumFractionDigits: 1 })} ${unit}`).join(' + ')
/** For example ", 1,840 lb total". Nothing for a workout without weights. */
export const totalWords = (total: TotalWeight) => (total.length ? `, ${weights(total)} total` : '')

/** Sets that were not done are never mentioned. */
export const onlyDone = (workout: Workout) =>
  workout.exercises.map((entry) => ({ ...entry, sets: entry.sets.filter(isDone) })).filter(({ sets }) => sets.length)

/** Always the real date, because a copied text is read later. For example "Fri, Jan 1, 2027". */
export const onDay = (time: string) =>
  new Date(time).toLocaleDateString('en-US', { weekday: 'short', month: 'short', day: 'numeric', year: 'numeric' })

/** For example "Total: 5 sets, 990 lb". */
export const totalLine = (workout: PastWorkout) =>
  [`Total: ${count(allSets(workout).filter(isDone).length, 'set')}`, weights(workout.total_weight)].filter(Boolean).join(', ')

/** The workout as plain text, for a message to a coach. */
export const asText = (workout: PastWorkout, unit: WeightUnit) => [
  `${workout.name_snapshot}\n${onDay(workout.started_at)}, ${lasted(workout)}`,
  ...onlyDone(workout).map(({ name_snapshot, sets }) =>
    [`${name_snapshot}: ${count(sets.length, 'set')}`, ...sets.map((set, at) => `${at + 1}. ${result(set, unit)}`)].join('\n')),
  totalLine(workout),
].join('\n\n')

/** Splits a newest-first list into months, for example "December" or "December 2025". */
export function byMonth<T extends { started_at: string }>(workouts: T[]) {
  const months: { name: string; workouts: T[] }[] = []
  for (const workout of workouts) {
    const start = new Date(workout.started_at)
    const name = start.toLocaleDateString('en-US', {
      month: 'long', year: start.getFullYear() === new Date().getFullYear() ? undefined : 'numeric',
    })
    if (months.at(-1)?.name === name) months.at(-1)!.workouts.push(workout)
    else months.push({ name, workouts: [workout] })
  }
  return months
}
