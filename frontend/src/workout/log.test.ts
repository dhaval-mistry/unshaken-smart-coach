import { expect, test } from 'vitest'
import type { Did, PastWorkout } from '../api/workouts'
import { asText, byMonth, lasted, partOfDay, result, toDid, when } from './log'

const none: Did = { actual_reps: null, actual_duration_seconds: null, actual_distance_meters: null, actual_weight: null, weight_unit: null }

test('results read like people say them', () => {
  expect(result({ ...none, actual_reps: 1 }, 'lb')).toBe('1 rep')
  expect(result({ ...none, actual_reps: 8, actual_weight: '45.500', weight_unit: 'kg' }, 'lb')).toBe('45.5 kg × 8')
  expect(result({ ...none, actual_duration_seconds: 45 }, 'lb')).toBe('45 sec')
  expect(result({ ...none, actual_duration_seconds: 90 }, 'lb')).toBe('1:30 min')
  expect(result({ ...none, actual_duration_seconds: 1500, actual_distance_meters: '5000.000' }, 'kg')).toBe('5 km in 25:00')
  expect(result({ ...none, actual_duration_seconds: 1500, actual_distance_meters: 4988.966 }, 'lb')).toBe('3.1 mi in 25:00')
})

test('a hidden weight on a timed set is not saved as done', () => {
  const typed = { set_number: 1, target_reps: null, target_duration_seconds: 60, target_distance_meters: null, suggested_weight: '10', weight_unit: 'kg' as const, rest_seconds: 60 }
  expect(toDid('duration', typed)).toEqual({ ...none, actual_duration_seconds: 60 })
})

test('past workouts say the day and how long', () => {
  const now = new Date()
  const at = (days: number, minutes = 0) => new Date(now.getFullYear(), now.getMonth(), now.getDate() - days, 0, minutes).toISOString()
  // Some browsers put a narrow space before AM.
  const said = (time: string) => when(time).replace(/\u202f/g, ' ')
  expect(said(at(0))).toMatch(/^Today, \d+:\d\d [AP]M$/)
  expect(said(at(1))).toMatch(/^Yesterday, /)
  expect(said(new Date(2020, 11, 24, 8, 35).toISOString())).toBe('Thu, Dec 24, 2020, 8:35 AM')
  expect(lasted({ started_at: at(1), finished_at: at(1, 65) })).toBe('1 h 5 min')
  expect(lasted({ started_at: '2020-12-24T12:00:00Z', finished_at: '2020-12-24T12:41:59Z' })).toBe('41 min')
  expect(byMonth([{ started_at: at(0) }])[0]?.name).toBe(new Date(at(0)).toLocaleDateString('en-US', { month: 'long' }))
})

test('a copied workout has the real date, and nothing about sets not done', () => {
  const start = new Date()
  const set = (actual: Partial<Did>, status = 'completed') => ({ ...none, ...actual, status })
  const workout = {
    name_snapshot: 'Push Day', started_at: start.toISOString(), finished_at: new Date(+start + 48 * 60000).toISOString(), total_weight: [],
    exercises: [
      { name_snapshot: 'Push Up', sets: [set({ actual_reps: 12 }), set({}, 'pending')] },
      { name_snapshot: 'Lunge', sets: [set({}, 'pending')] },
    ],
  } as unknown as PastWorkout
  const text = asText(workout, 'lb')
  expect(text).not.toMatch(/Today|Lunge|null|http|@/)
  expect(text).toContain(`${start.getFullYear()}, 48 min`)
  expect(text).toMatch(/\n\nPush Up: 1 set\n1\. 12 reps\n\nTotal: 1 set$/)
})

test('an empty workout is named after the time of day', () => {
  expect([0, 11, 12, 16, 17, 23].map(partOfDay)).toEqual(['Morning', 'Morning', 'Afternoon', 'Afternoon', 'Evening', 'Evening'].map((part) => `${part} workout`))
})
