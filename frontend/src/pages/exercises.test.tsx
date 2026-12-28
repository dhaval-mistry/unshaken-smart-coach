import { fireEvent, screen, waitFor } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { expect, test } from 'vitest'
import { open, sent, SIGNED_IN, type Reply } from '../test/open'

const ok = (body: unknown, status = 200): Reply => ({ status, body })
const LIST = 'GET /exercises?limit=50'
const PARTS = { 'GET /body-parts': [ok({ items: [{ id: 1, name: 'None' }, { id: 8, name: 'Legs' }] })] }
const SQUAT = { id: 'e1', name: 'Barbell Back Squat', body_part_id: 8, measurement_kind: 'reps', source_type: 'provider', picture: '/pictures/v/small/squat.webp' }
const MINE = { id: 'e2', name: 'Wall sit', body_part_id: 8, measurement_kind: 'duration', source_type: 'custom', picture: null }
const page = (...items: object[]) => ok({ items, next_cursor: null })
const HOW = {
  id: 'e1', name: SQUAT.name, type: 'Barbell', body_part: 'Legs', measurement_kind: 'reps', source_type: 'provider',
  picture: SQUAT.picture, moving_picture: '/pictures/v/moving/squat.webp', steps: ['Stand tall.', 'Sit back.'], muscles: ['Quads'],
  helper_muscles: [], equipment: ['Barbell', 'Squat Rack'],
  credit: { name: 'Open set', author: 'Laurent Wu', url: 'https://example.test/set', license: 'CC BY 4.0', license_url: 'https://example.test/license' },
}
const set = (session_id: string, started_at: string, actual_reps: number) =>
  ({ session_id, started_at, actual_reps, actual_weight: '25', weight_unit: 'lb', actual_duration_seconds: null, actual_distance_meters: null })
const PAST = 'GET /exercises/e1/performances?limit=50'
const picture = () => screen.getByAltText<HTMLImageElement>(/How to do/).getAttribute('src')

test('finds an exercise, shows how to do it, and Back keeps the search', async () => {
  open('/exercises', {
    ...SIGNED_IN, ...PARTS, [LIST]: [page(SQUAT, MINE)], 'GET /exercises?limit=50&q=squat': [page(SQUAT)],
    'GET /exercises/e1': [ok(HOW)],
    [PAST]: [ok({ items: [set('w2', '2026-12-20T12:00:00Z', 12), set('w2', '2026-12-20T12:00:00Z', 9), set('w1', '2026-12-13T12:00:00Z', 10)], next_cursor: null })],
  })
  expect(await screen.findByRole('link', { name: /Wall sit\s*Legs, yours/ })).toBeTruthy()
  expect(document.querySelector('.tile img')?.getAttribute('src')).toBe(SQUAT.picture)
  await userEvent.type(screen.getByLabelText('Search exercises'), 'squat')
  await waitFor(() => expect(screen.queryByText('Wall sit')).toBeNull())
  await userEvent.click(await screen.findByRole('link', { name: /Back Squat/ }))

  expect(await screen.findByRole('heading', { name: SQUAT.name })).toBeTruthy()
  expect(screen.getByText('Legs. Needs Barbell, Squat Rack')).toBeTruthy()
  expect(screen.getByText('Sit back.')).toBeTruthy()
  expect(picture()).toBe(HOW.picture)
  await userEvent.click(screen.getByRole('button', { name: 'Play' }))
  expect(picture()).toBe(HOW.moving_picture)
  await userEvent.click(screen.getByRole('button', { name: 'Pause' }))
  expect(picture()).toBe(HOW.picture)
  // One line for each workout: the newest set of that day.
  expect(await screen.findByText('25 lb × 12')).toBeTruthy()
  expect(screen.getByText('25 lb × 10')).toBeTruthy()
  expect(screen.queryByText('25 lb × 9')).toBeNull()
  expect(screen.getByRole('link', { name: 'CC BY 4.0' }).getAttribute('href')).toBe(HOW.credit.license_url)

  await userEvent.click(screen.getByRole('button', { name: 'Back' }))
  expect((await screen.findByLabelText<HTMLInputElement>('Search exercises')).value).toBe('squat')
})

test('an exercise without a picture, steps or past sets stays simple', async () => {
  const { router } = open('/exercises/e2', {
    ...SIGNED_IN, ...PARTS, [LIST]: [page(MINE)],
    'GET /exercises/e2': [ok({ ...HOW, ...MINE, body_part: 'None', moving_picture: null, steps: [], equipment: [], credit: null })],
    'GET /exercises/e2/performances?limit=50': [ok({ items: [], next_cursor: null })],
  })
  expect(await screen.findByRole('heading', { name: 'Wall sit' })).toBeTruthy()
  expect(screen.queryByRole('img', { name: /How to do/ })).toBeNull()
  expect(screen.queryByText(/None|equipment|Last times|Picture and steps/)).toBeNull()
  // Opened from a saved address, so there is no page before it.
  await userEvent.click(screen.getByRole('button', { name: 'Back' }))
  await waitFor(() => expect(router.state.location.pathname).toBe('/exercises'))
})

test('a picture that does not load becomes the first letter', async () => {
  open('/exercises', { ...SIGNED_IN, ...PARTS, [LIST]: [page(SQUAT)] })
  await screen.findByRole('link', { name: /Back Squat/ })
  fireEvent.error(document.querySelector('.tile img')!)
  expect(document.querySelector('.tile')?.textContent).toBe('B')
})

test('makes an exercise from the Exercises page', async () => {
  const fetch = open('/exercises', {
    ...SIGNED_IN, ...PARTS, [LIST]: [page()], 'GET /exercise-categories': [ok({ items: [{ id: 9, name: 'Kettlebell' }] })],
    'POST /exercises': [ok({ ...MINE, name: 'Swing' }, 201)],
    'GET /exercises/e2': [ok({ ...HOW, ...MINE, name: 'Swing', moving_picture: null, steps: [], equipment: [], credit: null })],
    'GET /exercises/e2/performances?limit=50': [ok({ items: [], next_cursor: null })],
  })
  await userEvent.click(await screen.findByRole('link', { name: 'New exercise' }))
  await userEvent.type(await screen.findByLabelText('Name'), 'Swing')
  await userEvent.selectOptions(screen.getByLabelText('Type'), 'Kettlebell')
  await userEvent.selectOptions(screen.getByLabelText('Body part'), 'Legs')
  await userEvent.click(screen.getByRole('button', { name: 'Save exercise' }))
  expect(await screen.findByRole('heading', { name: 'Swing' })).toBeTruthy()
  expect(sent(fetch, '/exercises', 'POST')).toHaveLength(1)
})
