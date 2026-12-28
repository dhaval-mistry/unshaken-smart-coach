import { screen, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { expect, test } from 'vitest'
import { NO, open, SESSION, SIGNED_IN, type Reply } from '../test/open'
import { setWidth } from '../test/setup'

const ok = (body: unknown): Reply => ({ status: 200, body })
const LIST = 'GET /workout-history?limit=50'
const LEGS = { id: 'w2', name_snapshot: 'Leg Day', status: 'completed', started_at: '2020-12-24T12:00:00Z', finished_at: '2020-12-24T12:41:00Z' }
const PUSH = { ...LEGS, id: 'w1', name_snapshot: 'Push Day', started_at: '2020-12-22T12:00:00Z', finished_at: '2020-12-22T13:05:00Z' }
const set = (id: string, reps: number | null, more = {}) => ({
  id, set_number: 1, status: reps ? 'completed' : 'pending', actual_reps: reps, actual_weight: reps && '30.000', weight_unit: reps && 'kg',
  actual_duration_seconds: null, actual_distance_meters: null, ...more,
})
const entry = (id: string, name_snapshot: string, sets: object[], exercise_id: string | null = id) =>
  ({ id, exercise_id, position: 1, name_snapshot, measurement_kind_snapshot: 'reps', picture: null, sets })
const DETAIL = ok({
  ...LEGS,
  exercises: [
    entry('e1', 'Squat', [set('s1', 12), set('s2', 10), set('s3', null)]),
    entry('e2', 'Lunge', [set('s4', null)]),
    entry('e3', 'Plank', [set('s5', null, { status: 'completed', actual_duration_seconds: 45 })], null),
  ],
})
const signedIn = (more: Record<string, Reply[]>) => ({ ...SIGNED_IN, [LIST]: [ok({ items: [LEGS], next_cursor: 'a+b' })], 'GET /workout-history/w2': [DETAIL], ...more })

test('lists past workouts, shows more, and opens one with only the sets done', async () => {
  open('/history', signedIn({ [`${LIST}&cursor=a%2Bb`]: ['offline', ok({ items: [PUSH], next_cursor: null })] }))
  await userEvent.click(await screen.findByRole('button', { name: 'Show more' }))
  expect((await screen.findByRole('alert')).textContent).toContain("Can't connect")
  await userEvent.click(screen.getByRole('button', { name: 'Show more' }))
  expect(await screen.findByRole('link', { name: /Push Day\s*Tue, Dec 22, 2020, 1 h 5 min/ })).toBeTruthy()
  expect(screen.queryByRole('button', { name: 'Show more' })).toBeNull()

  await userEvent.click(screen.getByRole('link', { name: /Leg Day/ }))
  expect(await screen.findByRole('heading', { name: 'Leg Day' })).toBeTruthy()
  // Weights keep the unit they were logged in.
  expect(screen.getByText('30 kg × 12')).toBeTruthy()
  expect(screen.getByText('45 sec')).toBeTruthy()
  expect(screen.getByText(/41 min, 3 sets/)).toBeTruthy()
  expect(screen.queryByText('Lunge')).toBeNull()
  expect(document.body.textContent).not.toMatch(/skipped|pending|null/i)
  expect(screen.getByRole('link', { name: /Squat/ }).getAttribute('href')).toBe('/exercises/e1')
  expect(screen.queryByRole('link', { name: /Plank/ })).toBeNull()
  await userEvent.click(within(screen.getByRole('main')).getByRole('link', { name: 'History' }))
  expect(await screen.findByRole('heading', { name: 'History' })).toBeTruthy()
})

test('signed out while loading more goes to sign-in', async () => {
  open('/history', signedIn({ 'GET /auth/session': [SESSION, NO], [`${LIST}&cursor=a%2Bb`]: [NO] }))
  await userEvent.click(await screen.findByRole('button', { name: 'Show more' }))
  expect(await screen.findByRole('link', { name: 'Continue with Google' })).toBeTruthy()
})

test('a wide screen shows the newest workout beside the list', async () => {
  setWidth('wide')
  open('/history', signedIn({}))
  expect(await screen.findByRole('heading', { name: 'Leg Day' })).toBeTruthy()
  expect(screen.getByRole('link', { name: /Leg Day/ }).getAttribute('aria-current')).toBe('true')
})

test('no workouts yet, and a workout that is gone', async () => {
  const { router } = open('/history', { ...SIGNED_IN, 'GET /workout-history/w9': [{ status: 404, body: {} }] })
  expect(await screen.findByText(/No workouts yet/)).toBeTruthy()
  await router.navigate('/history/w9')
  expect((await screen.findByRole('alert')).textContent).toBe("This workout isn't here any more.")
})
