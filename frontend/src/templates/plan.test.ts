import { expect, test } from 'vitest'
import type { Entry, Kind, Target } from '../api/templates'
import { copySet, isChanged, newEntry, PlanProblem, summary, toDraft, toPlan } from './plan'

const set = (values: Partial<Target>, number = 1): Target => ({
  set_number: number, target_reps: null, target_duration_seconds: null, target_distance_meters: null,
  suggested_weight: null, weight_unit: null, rest_seconds: 120, ...values,
})
const entry = (measurement_kind: Kind, ...sets: Target[]): Entry => ({ exercise_id: 'x', name: 'Squat', measurement_kind, position: 1, sets })
const draftOf = (kind: Kind, typed: object) => {
  const draft = { name: ' Legs ', entries: [newEntry({ id: 'x', name: 'Squat', body_part_id: 1, measurement_kind: kind, source_type: 'custom' }, 'lb')] }
  Object.assign(draft.entries[0]!.sets[0]!, typed)
  return draft
}
const firstSet = (draft: ReturnType<typeof draftOf>, unit: 'lb' | 'kg' = 'lb') => toPlan(draft, unit).exercises[0]!.sets[0]

test('an unchanged template saves exactly what it had', () => {
  const saved = [
    entry('reps', set({ target_reps: 12, suggested_weight: '22.500', weight_unit: 'kg', rest_seconds: 75 }), set({ target_reps: 10, rest_seconds: 0 }, 2)),
    // 5 km shows as 3.11 mi. Saving must not turn it into 5005 m.
    { ...entry('duration_distance', set({ target_duration_seconds: 1505, target_distance_meters: '5000.000', suggested_weight: '10.000', weight_unit: 'kg' })), position: 2 },
  ]
  const draft = toDraft('Legs', saved, 'lb')
  expect(draft.entries[1]!.sets[0]).toMatchObject({ minutes: '25', seconds: '05', distance: '3.11' })
  expect(draft.entries[0]!.rest).toBeNull()
  const plan = toPlan(draft, 'lb')
  expect(plan.exercises.map(({ sets }) => sets)).toEqual([
    [{ ...saved[0]!.sets[0], suggested_weight: '22.5' }, saved[0]!.sets[1]],
    [saved[1]!.sets[0]],
  ])
})

test.each([
  ['reps', { reps: '8', weight: '' }, { target_reps: 8, suggested_weight: null, weight_unit: null }],
  ['reps', { reps: '8', weight: '0' }, { suggested_weight: '0', weight_unit: 'lb' }],
  ['reps', { reps: '8', weight: '2,5' }, { suggested_weight: '2.5' }],
  ['duration', { minutes: '', seconds: '45' }, { target_duration_seconds: 45, target_reps: null }],
  ['duration', { minutes: '1', seconds: '90' }, { target_duration_seconds: 150 }],
  ['duration_distance', { minutes: '10', distance: '1' }, { target_duration_seconds: 600, target_distance_meters: '1609.344' }],
] as const)('%s typed as %o', (kind, typed, expected) => {
  expect(firstSet(draftOf(kind, typed))).toMatchObject({ set_number: 1, rest_seconds: 120, ...expected })
})

test('distance uses kilometers for people who use kg', () => {
  expect(firstSet(draftOf('duration_distance', { minutes: '10', distance: '2.5' }), 'kg')).toMatchObject({ target_distance_meters: '2500' })
})

test.each([
  ['reps', { reps: '' }, 'Squat: add reps to set 1.'],
  ['reps', { reps: '0' }, 'Squat: add reps to set 1.'],
  ['reps', { reps: '8.5' }, 'Squat: add reps to set 1.'],
  ['reps', { reps: '8', weight: '-5' }, 'Squat: check the weight in set 1.'],
  ['reps', { reps: '8', weight: '1,000' }, 'Squat: check the weight in set 1.'],
  ['reps', { reps: '8', weight: '1e3' }, 'Squat: check the weight in set 1.'],
  ['duration', { minutes: '0', seconds: '0' }, 'Squat: add seconds to set 1.'],
  ['duration_distance', { minutes: '5', distance: '' }, 'Squat: add a distance to set 1.'],
  ['duration_distance', { minutes: '5', distance: '0' }, 'Squat: add a distance to set 1.'],
] as const)('%s %o is explained', (kind, typed, message) => {
  const draft = draftOf(kind, typed)
  expect(() => toPlan(draft, 'lb')).toThrow(new PlanProblem(message, draft.entries[0]!.key))
})

test('a template needs a name and an exercise', () => {
  expect(() => toPlan({ name: ' ', entries: [] }, 'lb')).toThrow('Give your template a name.')
  expect(() => toPlan({ name: 'Legs', entries: [] }, 'lb')).toThrow('Add at least one exercise.')
})

test('only real changes count as changes', () => {
  const draft = draftOf('reps', { reps: '8' })
  const [only] = draft.entries
  expect(isChanged(draft, { ...draft, entries: [{ ...only!, key: 99, sets: only!.sets.map(copySet) }] })).toBe(false)
  expect(isChanged(draft, { ...draft, name: 'Arms' })).toBe(true)
})

test.each([
  [entry('reps', set({ target_reps: 12, suggested_weight: '30.000', weight_unit: 'lb' })), '1 set of 12 reps, 30 lb'],
  [entry('reps', set({ target_reps: 12 }), set({ target_reps: 8 }, 2)), '2 sets of 8 to 12 reps'],
  [entry('reps', set({ target_reps: 1 })), '1 set of 1 rep'],
  [entry('reps', set({ target_reps: 5, suggested_weight: '20', weight_unit: 'kg' }), set({ target_reps: 5, suggested_weight: '45', weight_unit: 'lb' }, 2)), '2 sets of 5 reps'],
  [entry('duration', set({ target_duration_seconds: 45 })), '1 set of 45 sec'],
  [entry('duration_distance', set({ target_duration_seconds: 1200, target_distance_meters: '3218.688' })), '1 set of 20:00 min, 2 mi'],
] as const)('summary %#', (saved, words) => expect(summary(saved, 'lb')).toBe(words))
