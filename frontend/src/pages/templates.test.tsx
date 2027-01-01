import { act, cleanup, fireEvent, render, screen, waitFor, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { RouterProvider } from 'react-router'
import { expect, test, vi } from 'vitest'
import type { Target } from '../api/templates'
import { NO, open, sent, SESSION, SIGNED_IN, type Reply } from '../test/open'
import { setWidth } from '../test/setup'

const LIST = 'GET /workout-templates?limit=100'
const FIND = 'GET /exercises?limit=50'
const ok = (body: unknown, status = 200): Reply => ({ status, body })
const set = { set_number: 1, target_reps: 12, target_duration_seconds: null, target_distance_meters: null, suggested_weight: '30.000', weight_unit: 'lb', rest_seconds: 120 }
const LEGS = { id: 't1', name: 'Leg Day', version: 3, exercise_count: 1, template_type: 'personal' }
const PUSH = { ...LEGS, id: 't2', name: 'Push Day', exercise_count: 2 }
const DETAIL = { ...LEGS, exercises: [{ exercise_id: 'e1', name: 'Squat', measurement_kind: 'reps', position: 1, sets: [set] }] }
const PLANK = { id: 'e2', name: 'Plank', body_part_id: 6, measurement_kind: 'duration', source_type: 'custom' }
const PARTS = { 'GET /body-parts': [ok({ items: [{ id: 1, name: 'None' }, { id: 6, name: 'Core' }] })] }
const SAVED = { id: 't1', version: 4, exercise_count: 1 }
const legs = (...more: Reply[]) => ({ ...SIGNED_IN, [LIST]: [ok({ items: [LEGS], next_cursor: null })], 'GET /workout-templates/t1': [ok(DETAIL), ...more] })

const button = (name: string | RegExp) => screen.findByRole('button', { name })
const click = async (name: string | RegExp) => userEvent.click(await button(name))
async function type(label: string, text: string) {
  const input = await screen.findByLabelText(label)
  await userEvent.clear(input)
  if (text) await userEvent.type(input, text)
}
const body = (options: RequestInit | undefined) => JSON.parse(options!.body as string)

test('the list shows every page of templates, and one opens', async () => {
  open('/', {
    ...legs(),
    [LIST]: [ok({ items: [LEGS], next_cursor: 'a+b' })],
    'GET /workout-templates?limit=100&cursor=a%2Bb': [ok({ items: [PUSH], next_cursor: null })],
  })
  expect(await screen.findByRole('link', { name: /Push Day\s*2 exercises/ })).toBeTruthy()
  await userEvent.click(screen.getByRole('link', { name: /Leg Day\s*1 exercise$/ }))
  expect(await screen.findByRole('heading', { name: 'Leg Day' })).toBeTruthy()
  expect(screen.getByText('1 set of 12 reps, 30 lb')).toBeTruthy()
  expect(screen.queryByRole('link', { name: /Push Day/ })).toBeNull()
})

test('a wide screen shows the first template beside the list', async () => {
  setWidth('wide')
  open('/', legs())
  expect(await screen.findByRole('heading', { name: 'Leg Day' })).toBeTruthy()
  expect(screen.getByRole('link', { name: /Leg Day/ }).getAttribute('aria-current')).toBe('true')
})

test('a first template: make an exercise, fill the sets, save', async () => {
  const fetch = open('/', {
    ...legs(), ...PARTS, [LIST]: [ok({ items: [], next_cursor: null })],
    [FIND]: [ok({ items: [], next_cursor: null })],
    'GET /exercise-categories': [ok({ items: [{ id: 1, name: 'Barbell' }, { id: 8, name: 'Duration' }] })],
    'POST /exercises': [ok(PLANK, 201)],
    'POST /workout-templates': [ok(SAVED, 201)],
  })
  await userEvent.click(await screen.findByRole('link', { name: 'New template' }))
  await type('Template name', 'Core')
  await click('Add exercises')
  await click('New exercise')
  await type('Name', ' Plank ')
  await userEvent.selectOptions(screen.getByLabelText('Type'), 'Barbell')
  expect(screen.getByText(/You log weight and reps/)).toBeTruthy()
  await userEvent.selectOptions(screen.getByLabelText('Type'), 'Duration')
  expect(screen.getByText('You log seconds.')).toBeTruthy()
  await click('Save exercise')
  expect(screen.getByRole('alert').textContent).toBe('Please choose a body part.')
  await userEvent.selectOptions(screen.getByLabelText('Body part'), 'Core')
  await click('Save exercise')
  expect((await button('Select Plank')).getAttribute('aria-pressed')).toBe('true')
  expect(screen.getByText('Core, yours')).toBeTruthy()
  await click('Add 1 exercise')

  await click('Save')
  expect(screen.getByRole('alert').textContent).toBe('Plank: add seconds to set 1.')
  expect(screen.queryByLabelText('Set 1 minutes')).toBeNull()
  await type('Set 1 seconds', '45')
  await click('Add set')
  await type('Set 2 seconds', '30')
  await userEvent.selectOptions(screen.getByLabelText('Rest'), '1:00')
  await click('Save')
  expect(await screen.findByRole('heading', { name: 'Leg Day' })).toBeTruthy()

  expect(body(sent(fetch, '/exercises', 'POST')[0])).toEqual({ name: 'Plank', category_id: 8, body_part_id: 6 })
  const plan = body(sent(fetch, '/workout-templates', 'POST')[0])
  expect(plan).toMatchObject({ name: 'Core', exercises: [{ exercise_id: 'e2', position: 1 }] })
  expect(plan.exercises[0].sets.map((one: Target) => [one.set_number, one.target_duration_seconds, one.rest_seconds]))
    .toEqual([[1, 45, 60], [2, 30, 60]])
})

test('editing: search, add, move, remove and save with the version', async () => {
  const fetch = open('/templates/t1/edit', {
    ...legs(), ...PARTS, [FIND]: [ok({ items: [], next_cursor: null })],
    [`${FIND}&q=pla`]: [ok({ items: [PLANK], next_cursor: 'c2' })],
    [`${FIND}&q=pla&cursor=c2`]: ['offline', ok({ items: [{ ...PLANK, id: 'e3', name: 'Plank Up' }], next_cursor: null })],
    'PUT /workout-templates/t1': [ok(SAVED)],
  })
  await click('Add exercises')
  await userEvent.type(await screen.findByLabelText('Search exercises'), 'pla')
  await click('Show more')
  expect((await screen.findByRole('alert')).textContent).toContain("Can't connect")
  await click('Show more')
  await click('Select Plank Up')
  await click('Select Plank')
  await click('Add 2 exercises')
  await type('Set 1 seconds', '60')
  await click('Move up')
  await click(/^Plank\s*1 set/)
  await click('Remove exercise')
  await click('Save')
  expect(await screen.findByRole('heading', { name: 'Leg Day' })).toBeTruthy()
  const [put] = sent(fetch, '/workout-templates/t1', 'PUT')
  expect(put!.headers).toMatchObject({ 'X-CSRF-Token': 'session-proof' })
  expect(body(put)).toMatchObject({ expected_version: 3, exercises: [{ exercise_id: 'e3', position: 1 }, { exercise_id: 'e1', position: 2 }] })
})

test('leaving with changes asks first', async () => {
  open('/templates/t1/edit', legs())
  await type('Template name', 'Legs')
  await click('Cancel')
  await userEvent.click(within(await screen.findByRole('dialog')).getByRole('button', { name: 'Keep editing' }))
  expect((screen.getByLabelText('Template name') as HTMLInputElement).value).toBe('Legs')
  await click('Cancel')
  await click('Leave')
  expect(await screen.findByRole('heading', { name: 'Leg Day' })).toBeTruthy()
})

test('leaving without changes does not ask', async () => {
  open('/templates/t1/edit', legs())
  await click('Cancel')
  expect(await screen.findByRole('heading', { name: 'Leg Day' })).toBeTruthy()
})

test('delete asks first, then hides the template', async () => {
  const fetch = open('/templates/t1/edit', { ...legs(), 'DELETE /workout-templates/t1': [ok({}, 503), { status: 204 }] })
  await click('Delete template')
  await click('Keep it')
  expect(sent(fetch, '/workout-templates/t1', 'DELETE')).toHaveLength(0)
  await click('Delete template')
  await click('Delete')
  expect((await screen.findByRole('alert')).textContent).toContain('Please try again')
  await click('Delete')
  expect(await screen.findByRole('heading', { name: 'Workouts' })).toBeTruthy()
})

test('a template changed elsewhere can be loaded again', async () => {
  open('/templates/t1/edit', {
    ...legs(ok({ ...DETAIL, name: 'Leg Day 2', version: 4 })),
    'PUT /workout-templates/t1': [ok({}, 409)],
  })
  await type('Template name', 'Mine')
  await click('Save')
  await click('Load newer')
  await waitFor(() => expect((screen.getByLabelText('Template name') as HTMLInputElement).value).toBe('Leg Day 2'))
})

test('saving works after signing in again in another tab', async () => {
  const fetch = open('/templates/t1/edit', {
    ...legs(),
    'GET /auth/session': [SESSION, ok({ display_name: 'Jamie', preferred_weight_unit: 'lb', csrf_token: 'newer-proof' })],
    'PUT /workout-templates/t1': [ok({}, 403), ok(SAVED)],
  })
  await click('Save')
  expect(await screen.findByRole('heading', { name: 'Leg Day' })).toBeTruthy()
  expect(sent(fetch, '/workout-templates/t1', 'PUT')[1]!.headers).toMatchObject({ 'X-CSRF-Token': 'newer-proof' })
})

test('being signed out never loses typed work', async () => {
  open('/templates/t1/edit', { ...legs(), 'PUT /workout-templates/t1': [NO], [FIND]: [NO], 'GET /body-parts': [NO] })
  await type('Template name', 'Mine')
  await click('Save')
  expect((await screen.findByRole('alert')).textContent).toContain('signed out')
  await click('Add exercises')
  expect((await screen.findByRole('alert')).textContent).toContain('signed out')
  await click('Cancel')
  expect((await screen.findByLabelText('Template name') as HTMLInputElement).value).toBe('Mine')
})

test('a deleted template and a lost connection are explained', async () => {
  open('/templates/t1', { ...legs(), 'GET /workout-templates/t1': ['offline', ok({}, 404)] })
  expect((await screen.findByRole('alert')).textContent).toContain("Can't connect")
  await click('Try again')
  await waitFor(() => expect(screen.getByRole('alert').textContent).toContain("isn't here any more"))
})

test('basic templates have their own section, which stays closed when I close it', async () => {
  const both = { ...legs(), [LIST]: [ok({ items: [{ ...PUSH, name: 'Full Body', template_type: 'sample' }, LEGS], next_cursor: null })] }
  open('/', both)
  expect(await screen.findByRole('link', { name: /Full Body/ })).toBeTruthy()
  await click('Basic templates')
  expect(screen.queryByRole('link', { name: /Full Body/ })).toBeNull()
  expect(screen.getByRole('link', { name: /Leg Day/ })).toBeTruthy()
  cleanup()
  open('/', both)
  expect((await button('Basic templates')).getAttribute('aria-expanded')).toBe('false')
})

test('copying a basic template saves a new one of my own', async () => {
  const sample = ok({ ...DETAIL, template_type: 'sample' })
  const fetch = open('/templates/t1', { ...legs(), 'GET /workout-templates/t1': [sample, sample], 'POST /workout-templates': [ok({ ...SAVED, id: 't9' }, 201)], 'GET /workout-templates/t9': [ok({ ...DETAIL, id: 't9', name: 'My legs' })] })
  await userEvent.click(await screen.findByRole('link', { name: 'Copy' }))
  await type('Template name', 'My legs')
  expect(screen.queryByRole('button', { name: 'Delete template' })).toBeNull()
  await click('Save')
  expect(await screen.findByRole('link', { name: 'Edit' })).toBeTruthy()
  const [post] = sent(fetch, '/workout-templates', 'POST')
  expect(body(post)).toMatchObject({ name: 'My legs', exercises: [{ exercise_id: 'e1', sets: [{ target_reps: 12, rest_seconds: 120 }] }] })
  expect(body(post)).not.toHaveProperty('expected_version')
})

test('a shared sample cannot be edited', async () => {
  const sample = ok({ ...DETAIL, template_type: 'sample' })
  open('/templates/t1', { ...legs(), 'GET /workout-templates/t1': [sample] })
  await screen.findByRole('heading', { name: 'Leg Day' })
  expect(screen.queryByRole('link', { name: 'Edit' })).toBeNull()
})

test('Back never reopens an old form', async () => {
  const fetch = open('/', { ...legs(), ...PARTS, [FIND]: [ok({ items: [PLANK], next_cursor: null })], 'PUT /workout-templates/t1': [ok(SAVED)] })
  await userEvent.click(await screen.findByRole('link', { name: /Leg Day/ }))
  await userEvent.click(await screen.findByRole('link', { name: 'Edit' }))
  for (const choice of ['Select Plank', 'Cancel']) {
    await click('Add exercises')
    await click(choice)
    if (choice !== 'Cancel') await click('Add 1 exercise')
  }
  await type('Set 1 seconds', '30')
  await click('Save')
  expect(await screen.findByRole('link', { name: 'Edit' })).toBeTruthy()
  expect(sent(fetch, '/workout-templates/t1', 'PUT')).toHaveLength(1)
  await act(() => fetch.router.navigate(-1))
  expect(await screen.findByRole('heading', { name: 'Workouts' })).toBeTruthy()
})

test('leaving during a slow save does not pull me back', async () => {
  let answer = () => {}
  const fetch = open('/', { ...legs(), 'PUT /workout-templates/t1': [ok(SAVED)] })
  await userEvent.click(await screen.findByRole('link', { name: /Leg Day/ }))
  await userEvent.click(await screen.findByRole('link', { name: 'Edit' }))
  await type('Template name', 'Mine')
  fetch.mockImplementationOnce(() => new Promise((resolve) => { answer = () => resolve(new Response(JSON.stringify(SAVED))) }))
  await click('Save')
  expect(screen.getByLabelText('Template name').closest('[inert]')).toBeTruthy()
  await act(() => fetch.router.navigate('/history'))
  await click('Leave')
  await act(async () => answer())
  expect(await screen.findByRole('heading', { name: 'History' })).toBeTruthy()
})

const HOW = {
  ...PLANK, type: 'Duration', body_part: 'Core', picture: '/pictures/v/small/plank.webp', moving_picture: '/pictures/v/moving/plank.webp',
  steps: ['Lie down.', 'Lift up.'], muscles: [], helper_muscles: [], equipment: [], credit: null,
}
const SIDE = { ...PLANK, id: 'e3', name: 'Side Plank' }
const looking = (details: Reply = ok(HOW)) => ({
  ...legs(), ...PARTS, [FIND]: [ok({ items: [], next_cursor: null })],
  [`${FIND}&q=pla`]: [ok({ items: [SIDE], next_cursor: 'c2' })],
  [`${FIND}&q=pla&cursor=c2`]: [ok({ items: [PLANK], next_cursor: null })],
  'GET /exercises/e2': [details], 'GET /exercises/e2/performances?limit=50': [ok({ items: [], next_cursor: null })],
})
/** Types a name, searches, selects one exercise and opens the details of another. */
async function look() {
  await type('Template name', 'Mine')
  await click('Add exercises')
  await userEvent.type(await screen.findByLabelText('Search exercises'), 'pla')
  await click('Show more')
  await click('Select Side Plank')
  await button(/^Plank.*Details$/)
  document.documentElement.scrollTop = 420
  await click(/^Plank.*Details$/)
}
const pressed = async (name: string) => (await button(name)).getAttribute('aria-pressed')

test('the details of an exercise open from the list, and Back keeps everything', async () => {
  const fetch = open('/templates/t1/edit', looking())
  await look()
  expect(await screen.findByText('Lift up.')).toBeTruthy()
  expect(screen.getByRole('heading', { name: 'Plank' })).toBeTruthy()
  expect(screen.getByRole('button', { name: 'Play' })).toBeTruthy()
  expect(document.documentElement.scrollTop).toBe(0)
  expect(screen.queryByRole('heading', { name: 'Add exercises' })).toBeNull()
  // The phone's own Back button.
  await act(() => fetch.router.navigate(-1))

  expect((await screen.findByLabelText<HTMLInputElement>('Search exercises')).value).toBe('pla')
  expect(document.documentElement.scrollTop).toBe(420)
  expect(document.activeElement).toBe(await button(/^Plank.*Details$/))
  expect(await pressed('Select Side Plank')).toBe('true')
  expect(await pressed('Select Plank')).toBe('false')
  expect(sent(fetch, '/exercises?limit=50&q=pla')).toHaveLength(1)
  await click('Cancel')
  expect((await screen.findByLabelText<HTMLInputElement>('Template name')).value).toBe('Mine')
  // A list opened later starts at its own place.
  document.documentElement.scrollTop = 0
  await click('Add exercises')
  await screen.findByLabelText('Search exercises')
  expect(document.documentElement.scrollTop).toBe(0)
})

test('the details can select an exercise and remove it again', async () => {
  open('/templates/t1/edit', looking())
  await look()
  await click('Select this exercise')
  expect(await pressed('Select Plank')).toBe('true')
  await click(/^Plank.*Details$/)
  await click('Remove from selection')
  expect(await pressed('Select Plank')).toBe('false')
  await click(/^Plank.*Details$/)
  await click('Select this exercise')
  await click('Add 2 exercises')
  expect(await button(/^Side Plank\s*1 set/)).toBeTruthy()
  expect(await button(/^Plank\s*1 set/)).toBeTruthy()
  expect(screen.getByLabelText<HTMLInputElement>('Template name').value).toBe('Mine')
})

test('details that do not load never lose typed work', async () => {
  open('/templates/t1/edit', looking(NO))
  await look()
  expect((await screen.findByRole('alert')).textContent).toContain('signed out')
  await click('Back')
  await click('Cancel')
  expect((await screen.findByLabelText<HTMLInputElement>('Template name')).value).toBe('Mine')
})

test('after a refresh on the details, Back and Cancel still work', async () => {
  const fetch = open('/', looking())
  await userEvent.click(await screen.findByRole('link', { name: /Leg Day/ }))
  await userEvent.click(await screen.findByRole('link', { name: 'Edit' }))
  await click('Add exercises')
  await userEvent.type(await screen.findByLabelText('Search exercises'), 'pla')
  await click('Show more')
  await click(/^Plank.*Details$/)
  await screen.findByText('Lift up.')
  // A refresh starts the app again with the same address history.
  cleanup()
  render(<RouterProvider router={fetch.router} />)
  expect(await screen.findByText('Lift up.')).toBeTruthy()
  await click('Back')
  await click('Cancel')
  await click('Cancel')
  expect(await screen.findByRole('link', { name: 'Edit' })).toBeTruthy()
  await act(() => fetch.router.navigate(-1))
  expect(await screen.findByRole('heading', { name: 'Workouts' })).toBeTruthy()
})

const ARMS = { ...LEGS, id: 't3', name: 'Arm Day' }
const ORDER = 'PUT /workout-templates/order'
const three = (...answers: Reply[]) => ({ ...legs(), [LIST]: [ok({ items: [LEGS, PUSH, ARMS], next_cursor: null })], [ORDER]: answers })
const names = () => screen.getAllByText(/^(Leg|Push|Arm) Day$/).map((one) => one.textContent)
const orders = (fetch: ReturnType<typeof open>) => sent(fetch, '/workout-templates/order').map((one) => body(one).template_ids)

test('the arrows change the order, save it, and Done goes back to the list', async () => {
  const fetch = open('/', three({ status: 204 }))
  await click('Change order')
  expect(screen.queryByRole('button', { name: /^Start .* Day$/ })).toBeNull()
  await click('Move Leg Day up')
  expect(orders(fetch)).toEqual([])
  await click('Move Leg Day down')
  expect(names()).toEqual(['Push Day', 'Leg Day', 'Arm Day'])
  expect(document.activeElement).toBe(await button('Move Leg Day down'))
  expect(screen.getByText('Leg Day is now 2 of 3.')).toBeTruthy()
  await waitFor(() => expect(orders(fetch)).toEqual([['t2', 't1', 't3']]))
  await click('Done')
  expect(names()).toEqual(['Push Day', 'Leg Day', 'Arm Day'])
  expect(await button('Start Leg Day')).toBeTruthy()
  expect(sent(fetch, '/workout-templates?limit=100')).toHaveLength(1)
})

test('moves made during a slow save are sent after it, and only the newest', async () => {
  const fetch = open('/', three({ status: 204 }))
  await click('Change order')
  let answer = () => {}
  fetch.mockImplementationOnce(() => new Promise((resolve) => { answer = () => resolve(new Response(null, { status: 204 })) }))
  await click('Move Arm Day up')
  await click('Move Arm Day up')
  await click('Move Leg Day down')
  expect(orders(fetch)).toEqual([['t1', 't3', 't2']])
  await act(async () => answer())
  await waitFor(() => expect(orders(fetch)).toEqual([['t1', 't3', 't2'], ['t3', 't2', 't1']]))
  expect(names()).toEqual(['Arm Day', 'Push Day', 'Leg Day'])
})

test('an order that is not saved goes back to the last saved one', async () => {
  const fetch = open('/', three({ status: 204 }, 'offline', { status: 204 }))
  await click('Change order')
  await click('Move Arm Day up')
  await waitFor(() => expect(orders(fetch)).toHaveLength(1))
  await click('Move Arm Day up')
  expect((await screen.findByRole('alert')).textContent).toMatch(/wasn't saved.*Can't connect/)
  expect(names()).toEqual(['Leg Day', 'Arm Day', 'Push Day'])
  await click('Move Arm Day up')
  await waitFor(() => expect(orders(fetch)).toHaveLength(3))
  expect(names()).toEqual(['Arm Day', 'Leg Day', 'Push Day'])
  expect(screen.queryByRole('alert')).toBeNull()
})

test('a list that changed on another device is loaded again', async () => {
  const fetch = open('/', { ...three(ok({ error: { code: 'version_conflict' } }, 409)), [LIST]: [
    ok({ items: [LEGS, PUSH, ARMS], next_cursor: null }), ok({ items: [PUSH, LEGS], next_cursor: null }),
  ] })
  await click('Change order')
  await click('Move Arm Day up')
  expect((await screen.findByRole('alert')).textContent).toMatch(/changed somewhere else/)
  await waitFor(() => expect(names()).toEqual(['Push Day', 'Leg Day']))
  // The next workout may be the one that is gone.
  expect(sent(fetch, '/workout-templates/next')).toHaveLength(2)
})

/** The test browser gives every row no size and knows no fingers, so say where the rows are. */
function dragRows() {
  const rows = () => Array.from(document.querySelectorAll('.ordering li'))
  vi.spyOn(Element.prototype, 'getBoundingClientRect').mockImplementation(function rect(this: Element) {
    return { top: 200 + Math.max(0, rows().indexOf(this)) * 72, height: 72 } as DOMRect
  })
  vi.spyOn(Element.prototype, 'setPointerCapture').mockImplementation(() => {})
  return rows
}

test('dragging by the dots changes the order, and a cancelled drag does not', async () => {
  const fetch = open('/', three({ status: 204 }))
  await click('Change order')
  const rows = dragRows()
  const drag = (to: number, end: 'pointerUp' | 'pointerCancel') => {
    const grip = rows()[0]!.querySelector('.grip')!
    fireEvent.pointerDown(grip, { clientY: 236, button: 0 })
    fireEvent.pointerMove(grip, { clientY: to })
    fireEvent[end](grip, { clientY: to })
  }
  drag(350, 'pointerCancel')
  drag(250, 'pointerUp')
  expect(names()).toEqual(['Leg Day', 'Push Day', 'Arm Day'])
  expect(orders(fetch)).toEqual([])
  drag(350, 'pointerUp')
  expect(names()).toEqual(['Push Day', 'Leg Day', 'Arm Day'])
  await waitFor(() => expect(orders(fetch)).toEqual([['t2', 't1', 't3']]))
})

test('a second finger does not end or move the drag', async () => {
  const fetch = open('/', three({ status: 204 }))
  await click('Change order')
  const rows = dragRows()
  const grip = rows()[0]!.querySelector('.grip')!
  fireEvent.pointerDown(grip, { clientY: 236, button: 0, pointerId: 1 })
  fireEvent.pointerMove(grip, { clientY: 240, pointerId: 1 })
  fireEvent.pointerMove(rows()[2]!, { clientY: 380, pointerId: 2 })
  fireEvent.pointerUp(rows()[2]!, { clientY: 380, pointerId: 2 })
  expect(names()).toEqual(['Leg Day', 'Push Day', 'Arm Day'])
  expect(orders(fetch)).toEqual([])
  // A quick flick: the finger lets go further than its last movement.
  fireEvent.pointerUp(grip, { clientY: 400, pointerId: 1 })
  expect(names()).toEqual(['Push Day', 'Arm Day', 'Leg Day'])
  await waitFor(() => expect(orders(fetch)).toEqual([['t2', 't3', 't1']]))
})

test('a save that fails during a drag lets go, so the wrong template never moves', async () => {
  const fetch = open('/', three({ status: 204 }))
  await click('Change order')
  const rows = dragRows()
  let fail = () => {}
  fetch.mockImplementationOnce(() => new Promise((_, reject) => { fail = () => reject(new TypeError('offline')) }))
  await click('Move Leg Day down')
  const grip = rows()[0]!.querySelector('.grip')!
  fireEvent.pointerDown(grip, { clientY: 236, button: 0, pointerId: 1 })
  fireEvent.pointerMove(grip, { clientY: 380, pointerId: 1 })
  await act(async () => fail())
  await screen.findByRole('alert')
  expect(document.querySelector('.dragged')).toBeNull()
  fireEvent.pointerUp(grip, { clientY: 380, pointerId: 1 })
  expect(names()).toEqual(['Leg Day', 'Push Day', 'Arm Day'])
  expect(orders(fetch)).toHaveLength(1)
})

test('one template has no order to change', async () => {
  open('/', legs())
  await screen.findByRole('link', { name: /Leg Day/ })
  expect(screen.queryByRole('button', { name: 'Change order' })).toBeNull()
})

const NEXT = 'GET /workout-templates/next'
const upNext = (template: object | null, last_done_at: string | null = null) => ok({ template, last_done_at })
/** The card, once it has its answer. */
const card = () => waitFor(() => {
  const found = screen.getByRole('region', { name: 'Next workout' })
  expect(found.getAttribute('aria-busy')).toBe('false')
  return found
})

test('the next workout is above my templates, and starts with one tap', async () => {
  const fetch = open('/', { ...three(), [NEXT]: [upNext(PUSH, new Date(2026, 11, 28, 9).toISOString())], 'POST /workout-sessions': ['offline'] })
  expect((await card()).textContent).toBe('Next workoutPush DayLast done Mon, Dec 28, 2026Start')
  await click('Start next workout, Push Day')
  expect(body(sent(fetch, '/workout-sessions', 'POST')[0])).toEqual({ template_id: 't2' })
})

test('the next workout says when it was never finished', async () => {
  open('/', { ...three(), [NEXT]: [upNext(LEGS)] })
  expect((await card()).textContent).toContain('Not finished yet')
})

test('no next workout without own templates, during a workout, or when it does not load', async () => {
  const active = ok({ id: 'w1', source_template_id: null, source_template_version: null, name_snapshot: 'Now', started_at: new Date().toISOString(), exercises: [] })
  const cases: Record<string, Reply[]>[] = [{ [NEXT]: [upNext(null)] }, { [NEXT]: [upNext(LEGS)], 'GET /workout-sessions/active': [active] }, { [NEXT]: [ok({}, 503)] }]
  for (const given of cases) {
    const fetch = open('/', { ...three(), ...given })
    await screen.findByRole('link', { name: /Leg Day/ })
    if ('GET /workout-sessions/active' in given) await screen.findByText('Resume')
    await waitFor(() => expect(sent(fetch, '/workout-templates/next')).toHaveLength(1))
    await waitFor(() => expect(screen.queryByRole('region', { name: 'Next workout' })).toBeNull())
    expect(screen.queryByRole('alert')).toBeNull()
    cleanup()
  }
})

test('the next workout is asked again when only the first of two moves is saved', async () => {
  const fetch = open('/', { ...three('offline'), [NEXT]: [upNext(LEGS), upNext(PUSH)] })
  await card()
  await click('Change order')
  let answer = () => {}
  fetch.mockImplementationOnce(() => new Promise((resolve) => { answer = () => resolve(new Response(null, { status: 204 })) }))
  await click('Move Leg Day down')
  await click('Move Arm Day up')
  await act(async () => answer())
  await screen.findByRole('alert')
  expect(names()).toEqual(['Push Day', 'Leg Day', 'Arm Day'])
  await click('Done')
  expect((await card()).textContent).toContain('Push Day')
  expect(sent(fetch, '/workout-templates/next')).toHaveLength(2)
})

test('the card keeps its place while it loads, so the list does not jump', async () => {
  const fetch = open('/', { ...three(), [NEXT]: [upNext(PUSH)] })
  const answer = fetch.getMockImplementation()!
  let give = () => {}
  fetch.mockImplementation((...request) => String(request[0]).endsWith('/workout-templates/next')
    ? new Promise((resolve) => { give = () => resolve(answer(...request)) }) : answer(...request))
  await screen.findByRole('link', { name: /Leg Day/ })
  expect(((await button('Start next workout')) as HTMLButtonElement).disabled).toBe(true)
  await act(async () => give())
  expect((await card()).textContent).toContain('Push Day')
})

test('a new order can change the next workout', async () => {
  open('/', { ...three({ status: 204 }), [NEXT]: [upNext(LEGS), upNext(PUSH)] })
  await card()
  await click('Change order')
  expect(screen.queryByRole('region', { name: 'Next workout' })).toBeNull()
  await click('Move Leg Day down')
  await click('Done')
  await waitFor(async () => expect((await card()).textContent).toContain('Push Day'))
})
