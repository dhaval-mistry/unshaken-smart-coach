import { act, screen, waitFor } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { expect, test, vi } from 'vitest'
import { NO_WORKOUT, open, sent, SIGNED_IN, type Reply } from '../test/open'
import { setClipboard, setWidth } from '../test/setup'

const ok = (body: unknown, status = 200): Reply => ({ status, body })
const no = (status: number, code: string): Reply => ({ status, body: { error: { code, request_id: 'r' } } })
const ACTIVE = 'GET /workout-sessions/active'
const START = 'POST /workout-sessions'
const LAST = 'GET /exercises/e1/performances?limit=1'
const FINISH = 'POST /workout-sessions/w1/finish'

const blank = { actual_reps: null, actual_duration_seconds: null, actual_distance_meters: null, actual_weight: null, weight_unit: null, rest_started_at: null, target_duration_seconds_snapshot: null, target_distance_meters_snapshot: null }
const todo = (id: string, set_number: number, reps: number | null = 12, weight: number | null = 30) => ({
  ...blank, id, set_number, status: 'pending', rest_seconds: 90,
  target_reps_snapshot: reps, suggested_weight_snapshot: weight, suggested_weight_unit_snapshot: weight === null ? null : 'lb',
})
const did = (id: string, set_number: number, minutesAgo = 60) => ({
  ...todo(id, set_number), status: 'completed', actual_reps: 10, actual_weight: 35, weight_unit: 'lb',
  rest_started_at: new Date(Date.now() - minutesAgo * 60000).toISOString(),
})
type Sets = ReturnType<typeof todo | typeof did>[]
const entry = (n: number, name: string, sets: Sets) => ({ id: `x${n}`, exercise_id: `e${n}`, position: n, name_snapshot: name, measurement_kind_snapshot: 'reps', sets })
const workout = (exercises: ReturnType<typeof entry>[], source: string | null = 't1') => ok({
  id: 'w1', source_template_id: source, source_template_version: source && 4, name_snapshot: 'Leg Day', started_at: new Date(Date.now() - 48 * 60000 - 5000).toISOString(), exercises,
})
const SQUAT = entry(1, 'Squat', [todo('s1', 1), todo('s2', 2)])
const LUNGE = entry(2, 'Lunge', [todo('s3', 1, 20, null)])
const NONE = ok({ items: [], next_cursor: null })
const BASE = { ...SIGNED_IN, [LAST]: [NONE], 'GET /exercises/e2/performances?limit=1': [NONE], 'GET /exercises/e3/performances?limit=1': [NONE] }
const logged = (values: object) => ok({ ...blank, id: 's1', status: 'completed', completed_at: '2026-12-27T10:00:00Z', rest_started_at: '2026-12-27T10:00:00Z', rest_seconds: 90, ...values })

const button = (name: string | RegExp) => screen.findByRole('button', { name })
const click = async (name: string | RegExp) => userEvent.click(await button(name))
const body = (options: RequestInit | undefined) => JSON.parse(options!.body as string)
async function type(label: string, text: string) {
  const input = await screen.findByLabelText(label)
  await userEvent.clear(input)
  if (text) await userEvent.type(input, text)
}

test('start from a template, log a set with one tap, and rest', async () => {
  const fetch = open('/', {
    ...BASE,
    'GET /workout-templates?limit=100': [ok({ items: [{ id: 't1', name: 'Leg Day', version: 1, exercise_count: 2, template_type: 'personal' }], next_cursor: null })],
    [START]: [ok({ id: 'w1', status: 'in_progress' }, 201)],
    [ACTIVE]: [NO_WORKOUT, workout([SQUAT, LUNGE])],
    [LAST]: [ok({ items: [{ ...blank, actual_reps: 12, actual_weight: '25.000', weight_unit: 'lb' }], next_cursor: null })],
    'POST /workout-sessions/w1/sets/s1/complete': [logged({ actual_reps: 12, actual_weight: '30.000', weight_unit: 'lb' })],
  })
  await click('Start Leg Day')
  expect(await screen.findByText('Last time 25 lb × 12')).toBeTruthy()
  expect(body(sent(fetch, '/workout-sessions')[0])).toEqual({ template_id: 't1' })
  expect(screen.getByText(/48:0\d, 0 of 3 sets/)).toBeTruthy()
  await click('Log set 1')
  expect(await screen.findByText('30 lb × 12')).toBeTruthy()
  expect(body(sent(fetch, '/workout-sessions/w1/sets/s1/complete')[0])).toEqual({
    actual_reps: 12, actual_duration_seconds: null, actual_distance_meters: null, actual_weight: '30', weight_unit: 'lb',
  })
  expect(screen.getByRole('timer').textContent).toBe('1:30')
  expect(screen.getByText('Next: set 2')).toBeTruthy()
  expect(screen.getByText(/1 of 3 sets/)).toBeTruthy()
  await click('Skip')
  expect(screen.queryByRole('timer')).toBeNull()
})

test('start empty, add an exercise, and the next set copies the last one', async () => {
  const press = entry(3, 'Press', [todo('p1', 1, null, null), todo('p2', 2, null, null), todo('p3', 3, null, null)])
  const fetch = open('/', {
    ...BASE,
    [START]: [ok({ id: 'w1', status: 'in_progress' }, 201)],
    [ACTIVE]: [NO_WORKOUT, workout([], null), workout([press], null)],
    'GET /body-parts': [ok({ items: [{ id: 1, name: 'None' }] })],
    'GET /exercises?limit=50': [ok({ items: [{ id: 'e3', name: 'Press', body_part_id: 1, measurement_kind: 'reps', source_type: 'custom' }], next_cursor: null })],
    'POST /workout-sessions/w1/exercises': [ok({ id: 'x3', position: 1, sets: [] }, 201)],
    'POST /workout-sessions/w1/sets/p1/complete': [logged({ id: 'p1', actual_reps: 8, actual_weight: '45.500', weight_unit: 'lb' })],
  })
  await click('Start empty workout')
  expect(body(sent(fetch, '/workout-sessions')[0]).name).toMatch(/^(Morning|Afternoon|Evening) workout$/)
  await click('Add exercise')
  await click('Select Press')
  await click('Add 1 exercise')
  await click('Log set 1')
  expect(screen.getByRole('alert').textContent).toBe('Press: add reps to set 1.')
  expect(body(sent(fetch, '/workout-sessions/w1/exercises')[0])).toEqual({ exercise_id: 'e3', position: 1, set_count: 3 })
  await type('Set 1 weight in lb', '45,5')
  await type('Set 1 reps', '8{Enter}')
  expect(await screen.findByText('45.5 lb × 8')).toBeTruthy()
  expect((screen.getByLabelText('Set 2 weight in lb') as HTMLInputElement).value).toBe('45.5')
  expect((screen.getByLabelText('Set 2 reps') as HTMLInputElement).value).toBe('8')
})

test('the details of an exercise keep a workout in progress as it was', async () => {
  const fetch = open('/workout', {
    ...BASE, [ACTIVE]: [workout([SQUAT])],
    'GET /body-parts': [ok({ items: [] })],
    'GET /exercises?limit=50': [ok({ items: [{ id: 'e3', name: 'Press', body_part_id: 1, measurement_kind: 'reps', source_type: 'custom' }], next_cursor: null })],
    'GET /exercises/e3': [ok({
      id: 'e3', name: 'Press', type: 'Barbell', body_part: 'Chest', measurement_kind: 'reps', source_type: 'custom',
      picture: null, moving_picture: null, steps: ['Push up.'], muscles: [], helper_muscles: [], equipment: [], credit: null,
    })],
    'GET /exercises/e3/performances?limit=50': [ok({ items: [], next_cursor: null })],
  })
  await type('Set 1 reps', '7')
  await click('Add exercise')
  await click(/^Press.*Details$/)
  expect(await screen.findByText('Push up.')).toBeTruthy()
  await click('Back')
  await click('Cancel')
  expect((await screen.findByLabelText<HTMLInputElement>('Set 1 reps')).value).toBe('7')
  expect(sent(fetch, '/workout-sessions/w1/exercises')).toHaveLength(0)
})

test('a second start offers the workout already in progress', async () => {
  open('/', { ...BASE, [START]: [no(409, 'active_workout_exists')], [ACTIVE]: [NO_WORKOUT, workout([SQUAT])] })
  await click('Start empty workout')
  await click('Resume it')
  expect(await screen.findByRole('heading', { name: 'Leg Day' })).toBeTruthy()
})

test('opening the app again shows the workout and the rest that is left', async () => {
  open('/', { ...BASE, [ACTIVE]: [workout([entry(1, 'Squat', [did('s1', 1, 0.5), todo('s2', 2)])])] })
  await userEvent.click(await screen.findByRole('link', { name: /Leg Day\s*In progress, 48 min\s*Resume/ }))
  expect(await screen.findByText('35 lb × 10')).toBeTruthy()
  expect(screen.getByRole('timer').textContent).toMatch(/^(1:00|0:59)$/)
})

test('a failed log keeps what was typed', async () => {
  const path = '/workout-sessions/w1/sets/s1/complete'
  const fetch = open('/workout', { ...BASE, [ACTIVE]: [workout([SQUAT])], [`POST ${path}`]: ['offline', logged({ actual_reps: 9, actual_weight: '30', weight_unit: 'lb' })] })
  await type('Set 1 reps', '9')
  await click('Log set 1')
  expect((await screen.findByRole('alert')).textContent).toMatch(/Can't connect/)
  expect((screen.getByLabelText('Set 1 reps') as HTMLInputElement).value).toBe('9')
  await click('Log set 1')
  expect(await screen.findByText('30 lb × 9')).toBeTruthy()
  expect(screen.queryByRole('alert')).toBeNull()
  expect(sent(fetch, path)).toHaveLength(2)
})

test('a set logged in another tab shows the newest workout', async () => {
  open('/workout', {
    ...BASE, [ACTIVE]: [workout([SQUAT]), workout([entry(1, 'Squat', [did('s1', 1), todo('s2', 2)])])],
    'POST /workout-sessions/w1/sets/s1/complete': [no(409, 'set_already_completed')],
  })
  await click('Log set 1')
  expect(await screen.findByText('35 lb × 10')).toBeTruthy()
  expect(screen.getByRole('alert').textContent).toMatch(/changed somewhere else/)
})

test('take away what will not be done today', async () => {
  const fetch = open('/workout', {
    ...BASE, [ACTIVE]: [workout([SQUAT, LUNGE]), workout([entry(1, 'Squat', [todo('s1', 1)]), LUNGE]), workout([LUNGE])],
    'DELETE /workout-sessions/w1/sets/s2': [{ status: 204 }],
    'DELETE /workout-sessions/w1/exercises/x1': [{ status: 204 }],
  })
  await click('Not doing it all today?')
  await click('Remove set 2')
  await waitFor(() => expect(screen.queryByLabelText('Set 2 reps')).toBeNull())
  await click('Not doing it all today?')
  await click('Remove exercise')
  expect(await screen.findByRole('heading', { name: 'Lunge' })).toBeTruthy()
  expect(sent(fetch, '/workout-sessions/w1/exercises/x1', 'DELETE')).toHaveLength(1)
})

test('add a set, and a retry never adds two', async () => {
  const path = '/workout-sessions/w1/exercises/x1/sets'
  const fetch = open('/workout', {
    ...BASE, [ACTIVE]: [workout([SQUAT]), workout([entry(1, 'Squat', [todo('s1', 1), todo('s2', 2), todo('s9', 3, null, null)])])],
    [`POST ${path}`]: ['offline', ok({ sets: [] }, 201)],
  })
  await click('Add set')
  await screen.findByRole('alert')
  await click('Add set')
  expect(await screen.findByLabelText('Set 3 reps')).toBeTruthy()
  const [first, second] = sent(fetch, path).map(body)
  expect(first).toEqual(second)
})

test('a wide screen shows the list and the open exercise together', async () => {
  setWidth('wide')
  open('/workout', { ...BASE, [ACTIVE]: [workout([SQUAT, LUNGE])] })
  expect(await screen.findByRole('heading', { name: 'Squat' })).toBeTruthy()
  await click(/Lunge\s*0 of 1/)
  expect(screen.getByRole('heading', { name: 'Lunge' })).toBeTruthy()
  expect(screen.getByRole('button', { name: /Squat\s*0 of 2/ })).toBeTruthy()
})

const target = (set_number: number) => ({ set_number, target_reps: 12, target_duration_seconds: null, target_distance_meters: null, suggested_weight: '30.000', weight_unit: 'lb', rest_seconds: 90 })
const TEMPLATE = ok({
  id: 't1', name: 'Leg Day', version: 4, exercise_count: 2, template_type: 'personal',
  exercises: [
    { exercise_id: 'e1', name: 'Squat', measurement_kind: 'reps', position: 1, sets: [target(1), target(2)] },
    { exercise_id: 'e2', name: 'Lunge', measurement_kind: 'reps', position: 2, sets: [target(1)] },
  ],
})
/** The same workout as History gives it, after Finish. */
const DONE = {
  'GET /workout-history/w1': [ok({
    id: 'w1', source_template_id: 't1', source_template_version: 4, name_snapshot: 'Leg Day', status: 'completed',
    started_at: new Date(2020, 11, 24, 12).toISOString(), finished_at: new Date(2020, 11, 24, 12, 48).toISOString(),
    exercises: [entry(1, 'Squat', [did('s1', 1)])], total_weight: [{ weight: '350.000', unit: 'lb' }],
  })],
}
const HALF = workout([entry(1, 'Squat', [did('s1', 1), todo('s2', 2)]), LUNGE])
const REMOVED = { 'DELETE /workout-sessions/w1/sets/s2': [{ status: 204 }], 'DELETE /workout-sessions/w1/exercises/x2': [{ status: 204 }] } satisfies Record<string, Reply[]>

test('finish leaves out undone sets and updates only what was done in the template', async () => {
  const fetch = open('/workout/finish', {
    ...BASE, ...DONE, ...REMOVED, [ACTIVE]: [HALF, NO_WORKOUT], 'GET /workout-templates/t1': [TEMPLATE],
    [FINISH]: [ok({ id: 'w1', status: 'completed', template_update: 'applied' })],
  })
  expect(await screen.findByText('2 sets not done')).toBeTruthy()
  expect(screen.getByText('48')).toBeTruthy()
  await userEvent.click(await screen.findByLabelText(/Update my template/))
  await click('Finish workout')
  expect(await screen.findByText('Workout saved.')).toBeTruthy()
  expect(sent(fetch, '/workout-sessions/w1/sets/s2', 'DELETE')).toHaveLength(1)
  expect(sent(fetch, '/workout-sessions/w1/exercises/x2', 'DELETE')).toHaveLength(1)
  const plan = body(sent(fetch, '/workout-sessions/w1/finish')[0])
  expect(plan.expected_version).toBe(4)
  expect(plan.target_plan).toEqual({
    name: 'Leg Day',
    exercises: [
      { exercise_id: 'e1', position: 1, sets: [{ ...target(1), target_reps: 10, suggested_weight: '35' }, target(2)] },
      { exercise_id: 'e2', position: 2, sets: [target(1)] },
    ],
  })
})

test('after Finish I see a summary and can copy it', async () => {
  const fetch = open('/workout/finish', {
    ...BASE, ...DONE, ...REMOVED, [ACTIVE]: [HALF, NO_WORKOUT], 'GET /workout-templates/t1': [TEMPLATE],
    [FINISH]: [ok({ id: 'w1', status: 'completed', template_update: 'declined' })],
  })
  await click('Finish workout')
  expect(await screen.findByRole('heading', { name: 'Leg Day' })).toBeTruthy()
  expect(screen.getByText('Workout saved.')).toBeTruthy()
  expect(screen.getByText('Thu, Dec 24, 2020, 48 min')).toBeTruthy()
  expect(screen.getByText('35 lb × 10')).toBeTruthy()
  expect(screen.getByText('Total: 1 set, 350 lb')).toBeTruthy()
  expect(document.querySelector('main img')).toBeNull()
  const before = fetch.mock.calls.length
  const copy = setClipboard()
  await click('Copy text')
  expect(copy.mock.calls).toEqual([['Leg Day\nThu, Dec 24, 2020, 48 min\n\nSquat: 1 set\n1. 35 lb × 10\n\nTotal: 1 set, 350 lb']])
  expect(await screen.findByText(/^Copied/)).toBeTruthy()
  // Copying sends nothing.
  expect(fetch.mock.calls).toHaveLength(before)
  await userEvent.click(screen.getByRole('link', { name: 'Done' }))
  expect(await screen.findByRole('heading', { name: 'Workouts' })).toBeTruthy()
})

test('a summary that does not load still says the workout is saved', async () => {
  open('/workout/finish', {
    ...BASE, ...DONE, ...REMOVED, 'GET /workout-history/w1': ['offline', ...DONE['GET /workout-history/w1']],
    [ACTIVE]: [HALF, NO_WORKOUT], 'GET /workout-templates/t1': [TEMPLATE],
    [FINISH]: [ok({ id: 'w1', status: 'completed', template_update: 'declined' })],
  })
  await click('Finish workout')
  expect((await screen.findByRole('alert')).textContent).toContain("Can't connect")
  expect(screen.getByText('Workout saved.')).toBeTruthy()
  expect(screen.getByRole('link', { name: 'Done' })).toBeTruthy()
  await click('Try again')
  expect(await screen.findByRole('heading', { name: 'Leg Day' })).toBeTruthy()
})

test('finish again after a lost answer', async () => {
  const fetch = open('/workout/finish', {
    ...BASE, ...DONE, [ACTIVE]: [HALF, NO_WORKOUT], 'GET /workout-templates/t1': [no(404, 'not_found')],
    'DELETE /workout-sessions/w1/sets/s2': [{ status: 204 }, no(409, 'workout_already_finished')],
    'DELETE /workout-sessions/w1/exercises/x2': [{ status: 204 }],
    [FINISH]: ['offline', ok({ id: 'w1', status: 'completed', template_update: 'conflict' })],
  })
  await click('Finish workout')
  expect((await screen.findByRole('alert')).textContent).toMatch(/Can't connect/)
  expect(screen.queryByLabelText(/Update my template/)).toBeNull()
  expect(body(sent(fetch, '/workout-sessions/w1/finish')[0])).toEqual({ update_template: false })
  await click('Finish workout')
  expect(await screen.findByText(/Workout saved. Your template changed somewhere else/)).toBeTruthy()
})

test('finish says when the template or the workout changed meanwhile', async () => {
  open('/workout/finish', {
    ...BASE, ...DONE, ...REMOVED, [ACTIVE]: [HALF, HALF, NO_WORKOUT], 'GET /workout-templates/t1': [TEMPLATE],
    [FINISH]: [no(409, 'unfinished_sets'), ok({ id: 'w1', status: 'completed', template_update: 'conflict' })],
  })
  await userEvent.click(await screen.findByLabelText(/Update my template/))
  await click('Finish workout')
  expect((await screen.findByRole('alert')).textContent).toMatch(/changed somewhere else/)
  expect(((await screen.findByLabelText(/Update my template/)) as HTMLInputElement).checked).toBe(true)
  await click('Finish workout')
  expect(await screen.findByText(/Workout saved. Your template changed somewhere else/)).toBeTruthy()
})

test('discard asks first', async () => {
  const fetch = open('/workout/finish', {
    ...BASE, [ACTIVE]: [workout([SQUAT], null), NO_WORKOUT],
    'POST /workout-sessions/w1/cancel': [ok({ id: 'w1', status: 'discarded' })],
  })
  expect(await screen.findByRole('heading', { name: 'Nothing logged yet' })).toBeTruthy()
  expect(screen.queryByRole('button', { name: 'Finish workout' })).toBeNull()
  await click('Discard workout')
  expect(sent(fetch, '/workout-sessions/w1/cancel')).toHaveLength(0)
  await click('Discard')
  expect(await screen.findByRole('heading', { name: 'Workouts' })).toBeTruthy()
  expect(body(sent(fetch, '/workout-sessions/w1/cancel')[0])).toEqual({ action: 'discard', confirm_discard_completed_work: true })
  expect(screen.queryByText('Workout saved.')).toBeNull()
})

test('taps made during a slow save wait for their turn', async () => {
  let resolve = () => {}
  const slow = new Promise<void>((done) => { resolve = done })
  const press = entry(3, 'Press', [todo('p1', 1, null, null)])
  const fetch = open('/workout', {
    ...BASE, [ACTIVE]: [workout([SQUAT]), workout([entry(1, 'Squat', [did('s1', 1), did('s2', 2)]), press])],
    'GET /body-parts': [ok({ items: [] })],
    'GET /exercises?limit=50': [ok({ items: [{ id: 'e3', name: 'Press', body_part_id: 1, measurement_kind: 'reps', source_type: 'custom' }], next_cursor: null })],
    'POST /workout-sessions/w1/sets/s1/complete': [logged({ actual_reps: 12, actual_weight: '30', weight_unit: 'lb' })],
    'POST /workout-sessions/w1/sets/s2/complete': [logged({ id: 's2', actual_reps: 12, actual_weight: '30', weight_unit: 'lb' })],
    'POST /workout-sessions/w1/exercises': [ok({ id: 'x3' }, 201)],
  })
  await button('Log set 1')
  const answer = fetch.getMockImplementation()!
  fetch.mockImplementation(async (url, options) => { if (url.endsWith('s1/complete')) await slow; return answer(url, options) })
  await click('Log set 1')
  await click('Log set 1')
  await click('Log set 2')
  await userEvent.click(screen.getByRole('link', { name: 'Finish' }))
  expect(fetch.router.state.location.pathname).toBe('/workout')
  await click('Add exercise')
  await click('Select Press')
  await click('Add 1 exercise')
  resolve()
  expect(await screen.findByRole('heading', { name: 'Press' })).toBeTruthy()
  expect(sent(fetch, '/workout-sessions/w1/sets/s1/complete')).toHaveLength(1)
  expect(sent(fetch, '/workout-sessions/w1/sets/s2/complete')).toHaveLength(1)
  expect(body(sent(fetch, '/workout-sessions/w1/exercises')[0]).position).toBe(2)
})

test('adding a set again after a lost refresh is the same request', async () => {
  const path = '/workout-sessions/w1/exercises/x1/sets'
  const fetch = open('/workout', { ...BASE, [ACTIVE]: [workout([SQUAT]), 'offline', workout([SQUAT])], [`POST ${path}`]: [ok({ sets: [] }, 201)] })
  await click('Add set')
  await screen.findByRole('alert')
  await click('Add set')
  await waitFor(() => expect(sent(fetch, path)).toHaveLength(2))
  const [first, second] = sent(fetch, path).map(body)
  expect(first).toEqual(second)
})

test('after a log the next button is ready, and Finish and back keeps typed numbers and the skip', async () => {
  const half = workout([entry(1, 'Squat', [did('s1', 1, 0), todo('s2', 2)])], null)
  open('/workout', {
    ...BASE, [ACTIVE]: [workout([SQUAT], null), half],
    'POST /workout-sessions/w1/sets/s1/complete': [logged({ actual_reps: 10, actual_weight: '35', weight_unit: 'lb' })],
  })
  await click('Log set 1')
  await waitFor(() => expect(document.activeElement).toBe(screen.getByRole('button', { name: 'Log set 2' })))
  await click('Skip')
  await type('Set 2 reps', '7')
  await userEvent.click(screen.getByRole('link', { name: 'Finish' }))
  await userEvent.click(await screen.findByRole('link', { name: 'Keep going' }))
  expect(((await screen.findByLabelText('Set 2 reps')) as HTMLInputElement).value).toBe('7')
  expect(screen.queryByRole('timer')).toBeNull()
})

test('no rest is left when every set is done', async () => {
  open('/workout', { ...BASE, [ACTIVE]: [workout([entry(1, 'Squat', [did('s1', 1, 0.1)])])] })
  expect(await screen.findByText('35 lb × 10')).toBeTruthy()
  expect(screen.queryByRole('timer')).toBeNull()
})

test('a template edited during the workout is not offered', async () => {
  const newer = { status: 200, body: { ...(TEMPLATE as { body: object }).body, version: 5 } }
  open('/workout/finish', { ...BASE, [ACTIVE]: [HALF], 'GET /workout-templates/t1': [newer] })
  expect(await screen.findByText(/Your template changed during this workout/)).toBeTruthy()
  expect(screen.queryByLabelText(/Update my template/)).toBeNull()
})

test('no workout in progress goes back to the list', async () => {
  vi.spyOn(console, 'error')
  open('/workout', BASE)
  expect(await screen.findByRole('heading', { name: 'Workouts' })).toBeTruthy()
})

test('looking at how to do an exercise keeps typed numbers and the open exercise', async () => {
  open('/workout', {
    ...BASE, [ACTIVE]: [workout([SQUAT, LUNGE])],
    'GET /exercises/e2': [ok({ id: 'e2', name: 'Lunge', body_part: 'Legs', source_type: 'provider', picture: '/p.webp', moving_picture: null, steps: ['Step out.'], equipment: [], credit: null })],
    'GET /exercises/e2/performances?limit=50': [NONE],
  })
  await click(/Lunge/)
  await type('Set 1 reps', '17')
  await userEvent.click(await screen.findByRole('link', { name: 'How to do Lunge' }))
  expect(await screen.findByText('Step out.')).toBeTruthy()
  expect(screen.getByText('Legs. No equipment')).toBeTruthy()
  await click('Back')
  expect(await screen.findByRole('heading', { name: 'Lunge' })).toBeTruthy()
  expect((await screen.findByLabelText<HTMLInputElement>('Set 1 reps')).value).toBe('17')
})

/** The test browser has no speaker and can't vibrate. This notes the pitch of each sound. */
function listen() {
  const heard: number[] = []
  const gain = { setValueAtTime() {}, exponentialRampToValueAtTime() {} }
  const resume = vi.fn(async function resume(this: { state: string }) { this.state = 'running' })
  vi.stubGlobal('AudioContext', class {
    state = 'suspended'
    currentTime = 0
    resume = resume
    async close() {}
    createGain() { return { gain, connect() {} } }
    createOscillator() {
      const frequency = { value: 0 }
      return { frequency, connect: (to: unknown) => to, start: () => heard.push(frequency.value), stop() {} }
    }
  })
  const vibrate = vi.fn()
  Object.defineProperty(navigator, 'vibrate', { configurable: true, value: vibrate })
  return { heard, vibrate }
}
/** Opens a workout that has this many seconds of rest left, and moves the clock by hand. */
async function restingFor(left: number, more: Record<string, Reply[]> = {}) {
  vi.useFakeTimers({ shouldAdvanceTime: true, toFake: ['setTimeout', 'clearTimeout', 'setInterval', 'clearInterval', 'Date'] })
  const sounds = listen()
  open('/workout', {
    ...BASE, [ACTIVE]: [workout([entry(1, 'Squat', [did('s1', 1, (90 - left) / 60), todo('s2', 2), todo('s3', 3)])])],
    'GET /exercises/e1': [ok({ id: 'e1', name: 'Squat', type: null, body_part: 'Legs', moving_picture: null, steps: [], muscles: [], helper_muscles: [], equipment: [], credit: null, source_type: 'provider', measurement_kind: 'reps', body_part_id: 1 })],
    ...more,
  })
  await screen.findByRole('timer')
  return sounds
}
const pass = async (seconds: number) => {
  for (let at = 0; at < seconds; at++) await act(async () => { await vi.advanceTimersByTimeAsync(1000) })
}
const LOW = 880
const HIGH = 1320

test('the rest beeps at 4, 3, 2 and 1, then sounds and vibrates, then goes away', async () => {
  const { heard, vibrate } = await restingFor(20)
  // Phones allow sound only after a tap.
  await userEvent.click(screen.getByRole('heading', { name: 'Leg Day' }))
  await pass(14)
  expect(heard).toEqual([])
  await pass(5)
  expect(heard.length).toBeGreaterThanOrEqual(3)
  expect(vibrate).not.toHaveBeenCalled()
  await pass(1)
  expect(heard).toEqual([LOW, LOW, LOW, LOW, HIGH])
  expect(vibrate).toHaveBeenCalledTimes(1)
  expect(screen.getByText('Rest done')).toBeTruthy()
  expect(screen.getByRole('timer').textContent).toBe('0:00')
  await pass(5)
  expect(screen.queryByRole('timer')).toBeNull()
  expect(heard).toHaveLength(5)
})

test('with the sound off it only vibrates, and the device remembers', async () => {
  const { heard, vibrate } = await restingFor(10)
  const sound = await button('Sound')
  expect(sound.getAttribute('aria-pressed')).toBe('true')
  await userEvent.click(sound)
  expect(sound.getAttribute('aria-pressed')).toBe('false')
  expect(localStorage.getItem('unshaken-sound')).toBe('off')
  await pass(10)
  expect(heard).toEqual([])
  expect(vibrate).toHaveBeenCalledTimes(1)
})

test('turning the sound on plays one beep', async () => {
  localStorage.setItem('unshaken-sound', 'off')
  const { heard } = await restingFor(60)
  await click('Sound')
  await waitFor(() => expect(heard).toEqual([LOW]))
})

test('a skipped rest makes no sound', async () => {
  const { heard, vibrate } = await restingFor(8)
  await click('Skip')
  await pass(10)
  expect(heard).toEqual([])
  expect(vibrate).not.toHaveBeenCalled()
})

test('the rest also sounds while looking at how to do the exercise', async () => {
  const { heard, vibrate } = await restingFor(12)
  await userEvent.click(screen.getAllByRole('link').find((link) => link.getAttribute('href')?.startsWith('/workout/how/'))!)
  await waitFor(() => expect(screen.queryByRole('timer')).toBeNull())
  await pass(12)
  expect(heard).toEqual([LOW, LOW, LOW, LOW, HIGH])
  expect(vibrate).toHaveBeenCalledTimes(1)
})

test('a workout finished during a rest stays quiet', async () => {
  const { heard, vibrate } = await restingFor(20, {
    ...DONE, ...REMOVED, 'GET /workout-templates/t1': [TEMPLATE],
    'DELETE /workout-sessions/w1/sets/s3': [{ status: 204 }],
    [FINISH]: [ok({ id: 'w1', status: 'completed', template_update: 'declined' })],
  })
  await userEvent.click(screen.getByRole('link', { name: 'Finish' }))
  await click('Finish workout')
  expect(await screen.findByText('Workout saved.')).toBeTruthy()
  await pass(20)
  expect(heard).toEqual([])
  expect(vibrate).not.toHaveBeenCalled()
})

test('a phone that slept through the end stays quiet, and the timer goes away', async () => {
  const { heard, vibrate } = await restingFor(30)
  await userEvent.click(screen.getByRole('heading', { name: 'Leg Day' }))
  await pass(1)
  // The clock moves on, but timers stood still during the sleep.
  vi.setSystemTime(Date.now() + 60_000)
  await pass(2)
  expect(screen.queryByRole('timer')).toBeNull()
  expect(heard).toEqual([])
  expect(vibrate).not.toHaveBeenCalled()
})
