import { screen, waitFor, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { expect, test } from 'vitest'
import { NO, open, sent, SESSION, SIGNED_IN, type Reply } from '../test/open'
import { setClipboard, setWidth } from '../test/setup'

const ok = (body: unknown): Reply => ({ status: 200, body })
const LIST = 'GET /workout-history?limit=50'
const LEGS = { id: 'w2', name_snapshot: 'Leg Day', status: 'completed', started_at: new Date(2020, 11, 24, 12).toISOString(), finished_at: new Date(2020, 11, 24, 12, 41).toISOString(),
  exercises: [{ name_snapshot: 'Squat', set_count: 2, best_set: { actual_reps: 12, actual_weight: '30.000', weight_unit: 'kg', actual_duration_seconds: null, actual_distance_meters: null } }],
  total_weight: [{ weight: '1840.000', unit: 'lb' }, { weight: '660.500', unit: 'kg' }],
}
const PUSH = {
  ...LEGS, id: 'w1', name_snapshot: 'Push Day', started_at: new Date(2020, 11, 22, 12).toISOString(), finished_at: new Date(2020, 11, 22, 13, 5).toISOString(), exercises: [], total_weight: [],
}
const NOV = { ...PUSH, id: 'w0', name_snapshot: 'Old Day', started_at: '2020-11-22T12:00:00Z', finished_at: '2020-11-22T12:05:00Z' }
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

test('lists past workouts by month, shows more, and opens one with only the sets done', async () => {
  open('/history', signedIn({ [`${LIST}&cursor=a%2Bb`]: ['offline', ok({ items: [PUSH, NOV], next_cursor: null })] }))
  expect((await screen.findByRole('link', { name: /Leg Day/ })).textContent).toMatch(/2 × Squat30 kg × 1241 min, 1,840 lb \+ 660.5 kg total$/)
  // The month may have more to load, so it has no number yet.
  expect(screen.getByRole('heading', { name: 'December 2020' })).toBeTruthy()
  expect(screen.queryByText(/^\d workouts?$/)).toBeNull()
  await userEvent.click(await screen.findByRole('button', { name: 'Show more' }))
  expect((await screen.findByRole('alert')).textContent).toContain("Can't connect")
  await userEvent.click(screen.getByRole('button', { name: 'Show more' }))
  expect((await screen.findByRole('link', { name: /Push Day/ })).textContent).toMatch(/Tue, Dec 22, 2020, \d+:00.[AP]M.*1 h 5 min$/)
  expect(screen.getByText('2 workouts')).toBeTruthy()
  expect(screen.getByRole('heading', { name: 'November 2020' })).toBeTruthy()
  expect(screen.getByText('1 workout')).toBeTruthy()
  expect(screen.queryByRole('button', { name: 'Show more' })).toBeNull()

  await userEvent.click(screen.getByRole('link', { name: /Leg Day/ }))
  expect(await screen.findByRole('heading', { name: 'Leg Day' })).toBeTruthy()
  // Weights keep the unit they were logged in.
  const list = screen.getByRole('main').textContent
  expect(list).toContain('1 30 kg × 122 30 kg × 10')
  expect(list).toContain('1 45 sec')
  expect(list).toContain('41 min, 3 sets, 1,840 lb + 660.5 kg total')
  expect(screen.queryByText('Lunge')).toBeNull()
  expect(document.body.textContent).not.toMatch(/skipped|pending|null/i)
  expect(screen.getByRole('link', { name: /Squat/ }).getAttribute('href')).toBe('/exercises/e1')
  expect(screen.queryByRole('link', { name: /Plank/ })).toBeNull()
  await userEvent.click(within(screen.getByRole('main')).getByRole('link', { name: 'History' }))
  expect(await screen.findByRole('heading', { name: 'History' })).toBeTruthy()
})

test('shades keep taking turns from one month to the next', async () => {
  open('/history', signedIn({ [LIST]: [ok({ items: [LEGS, NOV], next_cursor: null })] }))
  const card = (name: RegExp) => screen.getByRole('link', { name }).closest('li')!.className
  await screen.findByRole('link', { name: /Leg Day/ })
  expect([card(/Leg Day/), card(/Old Day/)]).toEqual(['shaded', ''])
})

test('a past workout can be copied, also when the browser refuses', async () => {
  open('/history/w2', signedIn({}))
  const button = await screen.findByRole('button', { name: 'Copy text' })
  await userEvent.click(button)
  const text = (await screen.findByLabelText<HTMLTextAreaElement>('Workout as text')).value
  expect(text).toMatch(/^Leg Day\nThu, Dec 24, 2020, 41 min\n\nSquat: 2 sets\n1\. 30 kg × 12\n2\. 30 kg × 10\n\nPlank: 1 set\n1\. 45 sec\n\nTotal: 3 sets, 1,840 lb \+ 660\.5 kg$/)
  expect(screen.getByRole('status').textContent).toContain("couldn't copy")
  const copy = setClipboard()
  await userEvent.click(button)
  expect(copy).toHaveBeenLastCalledWith(text)
  expect(await screen.findByText(/^Copied/)).toBeTruthy()
  expect(screen.queryByLabelText('Workout as text')).toBeNull()
})

test('does a past workout again', async () => {
  const fetch = open('/history/w2', signedIn({ 'POST /workout-sessions': [
    { status: 404, body: { error: { code: 'not_found' } } }, { status: 409, body: { error: { code: 'active_workout_exists' } } }, { status: 201, body: { id: 'n' } },
  ] }))
  const again = await screen.findByRole('button', { name: 'Do it again' })
  await userEvent.click(again)
  expect((await screen.findByRole('alert')).textContent).toBe("These exercises aren't here any more.")
  await userEvent.click(again)
  await userEvent.click(await screen.findByRole('button', { name: 'Not now' }))
  await userEvent.click(again)
  await waitFor(() => expect(fetch.router.state.location.pathname).toBe('/workout'))
  expect(sent(fetch, '/workout-sessions', 'POST').at(-1)?.body).toBe('{"past_workout_id":"w2"}')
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
  expect(screen.getByRole('button', { name: 'Do it again' })).toBeTruthy()
})

test('no workouts yet, and a workout that is gone', async () => {
  const { router } = open('/history', { ...SIGNED_IN, 'GET /workout-history/w9': [{ status: 404, body: {} }] })
  expect(await screen.findByText(/No workouts yet/)).toBeTruthy()
  await router.navigate('/history/w9')
  expect((await screen.findByRole('alert')).textContent).toBe("This workout isn't here any more.")
})
