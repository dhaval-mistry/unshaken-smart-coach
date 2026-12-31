import { fireEvent, screen, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { beforeEach, expect, test, vi } from 'vitest'
import { open, sent, SIGNED_IN, type Reply } from '../test/open'

beforeEach(() => {
  vi.useFakeTimers({ toFake: ['Date'], now: new Date(2026, 11, 30, 9) })
  return () => vi.useRealTimers()
})

const BODY = { preferred_weight_unit: 'lb', length_unit: 'in', height_cm: 177.8, target_weight_kg: 79.379 }
const DAYS = [
  { measured_on: '2026-10-15', weight_kg: 86.183, waist_cm: 96.52 },
  { measured_on: '2026-12-05', weight_kg: 84.368 },
  { measured_on: '2026-12-26', weight_kg: 83.007 },
  { measured_on: '2026-12-30', weight_kg: 82.554, body_fat_percent: 22 },
]
const progress = (my_body: object = BODY, entries: object[] = DAYS): Reply => ({ status: 200, body: { my_body, entries } })
const start = (path: string, more: Record<string, Reply[]> = {}) => open(path, { ...SIGNED_IN, 'GET /progress': [progress()], ...more })
const press = (name: string) => userEvent.click(screen.getByRole('button', { name }))
const bodyOf = (call?: RequestInit) => JSON.parse(call!.body as string)
/** Only the numbers that are there. */
const numbersOf = (call?: RequestInit) => Object.fromEntries(Object.entries(bodyOf(call)).filter(([, value]) => value !== null))

test('the chart starts with weight, one month and the target', async () => {
  start('/progress')
  expect(await screen.findByText('4 lb less since Dec 5 · 7 lb to target')).toBeTruthy()
  expect(screen.getByRole('img', { name: 'Weight: 186 lb on Dec 5, 182 lb on Dec 30, target 175 lb' })).toBeTruthy()
  expect(within(screen.getByRole('list')).getAllByRole('link').map((row) => row.textContent)).toEqual(
    ['Dec 30182 lb', 'Dec 26183 lb', 'Dec 5186 lb'])
  expect(screen.getByRole('button', { name: '1 month' }).getAttribute('aria-pressed')).toBe('true')

  await press('1 week')
  expect(screen.getByText('1 lb less since Dec 26 · 7 lb to target')).toBeTruthy()
  await press('3 months')
  expect(screen.getByText('8 lb less since Oct 15 · 7 lb to target')).toBeTruthy()
})

test('each tab shows its own number', async () => {
  start('/progress')
  await screen.findByRole('list')
  await press('Body fat')
  expect(screen.getByRole('img', { name: 'Body fat: 22% on Dec 30' })).toBeTruthy()
  await press('Waist')
  expect(screen.getByRole('link', { name: '38 in on Oct 15' })).toBeTruthy()
  await press('Calf')
  expect(screen.getByText('No calf numbers yet.')).toBeTruthy()
})

test('older numbers are converted when the units change', async () => {
  start('/progress', { 'GET /progress': [progress({ ...BODY, preferred_weight_unit: 'kg', length_unit: 'cm' })] })
  expect(await screen.findByText('1.8 kg less since Dec 5 · 3.2 kg to target')).toBeTruthy()
  await press('Waist')
  await press('3 months')
  expect(screen.getByRole('img', { name: 'Waist: 96.5 cm on Oct 15' })).toBeTruthy()
})

test('a new person sees how to start', async () => {
  start('/progress', { 'GET /progress': [progress(BODY, [])] })
  expect(await screen.findByText(/^Add your weight or a measurement to start/)).toBeTruthy()
  expect(screen.queryByRole('img', { name: /Weight/ })).toBeNull()
  await userEvent.click(screen.getByRole('link', { name: 'Add numbers' }))
  expect(await screen.findByLabelText('Weight (lb)')).toBeTruthy()
})

test('I save only what I know, in kg and cm', async () => {
  const fetch = start('/progress/add', { 'PUT /progress/entries/2026-12-29': [{ status: 200, body: {} }] })
  const date = await screen.findByLabelText<HTMLInputElement>('Date')
  expect(date.value).toBe('2026-12-30')
  fireEvent.change(date, { target: { value: '2026-12-29' } })
  await press('Save')
  expect(screen.getByRole('alert').textContent).toBe('Fill in at least one number.')

  await userEvent.type(screen.getByLabelText('Weight (lb)'), '182,5')
  await userEvent.type(screen.getByLabelText('Waist (inches)'), 'wide')
  await press('Save')
  expect(screen.getByRole('alert').textContent).toBe('Please check waist. Use a number such as 36 or 36.5.')
  expect(document.activeElement).toBe(screen.getByLabelText('Waist (inches)'))
  await userEvent.clear(screen.getByLabelText('Waist (inches)'))
  await userEvent.type(screen.getByLabelText('Waist (inches)'), '36.25')
  await press('Save')
  expect(await screen.findByRole('heading', { name: 'Progress' })).toBeTruthy()
  expect(numbersOf(sent(fetch, '/progress/entries/2026-12-29')[0])).toEqual({ weight_kg: 82.781, waist_cm: 92.08 })
})

test('a day that is already saved keeps its other numbers, exactly', async () => {
  const fetch = start('/progress/add', { 'PUT /progress/entries/2026-12-30': ['offline', { status: 200, body: {} }] })
  expect((await screen.findByLabelText<HTMLInputElement>('Weight (lb)')).value).toBe('182')
  expect(screen.getByText('You already have numbers for this day. Saving updates them.')).toBeTruthy()
  await userEvent.type(screen.getByLabelText('Neck (inches)'), '15')
  await press('Save')
  expect(screen.getByRole('alert').textContent).toMatch(/^Can't connect/)
  expect(screen.getByLabelText<HTMLInputElement>('Neck (inches)').value).toBe('15')
  await press('Save')
  await screen.findByRole('heading', { name: 'Progress' })
  expect(numbersOf(sent(fetch, '/progress/entries/2026-12-30')[1])).toEqual({ weight_kg: 82.554, body_fat_percent: 22, neck_cm: 38.1 })
})

test('numbers saved on another device in the meantime stay', async () => {
  const fetch = start('/progress/add', {
    'GET /progress': [progress(BODY, []), progress(BODY, [{ measured_on: '2026-12-30', weight_kg: 82.554 }])],
    'PUT /progress/entries/2026-12-30': [{ status: 200, body: {} }],
  })
  await userEvent.type(await screen.findByLabelText('Waist (inches)'), '36')
  await press('Save')
  await screen.findByRole('heading', { name: 'Progress' })
  expect(numbersOf(sent(fetch, '/progress/entries/2026-12-30')[0])).toEqual({ weight_kg: 82.554, waist_cm: 91.44 })
})

test('nothing is sent when the day is gone or can not be read again', async () => {
  const fetch = start('/progress/2026-12-26', { 'GET /progress': [progress(), 'offline', progress(BODY, [])] })
  await screen.findByRole('button', { name: 'Delete this day' })
  await press('Save')
  expect((await screen.findByRole('alert')).textContent).toMatch(/^Can't connect/)
  await press('Save')
  expect(await screen.findByText(/^This day was deleted on another device/)).toBeTruthy()
  expect(sent(fetch, '/progress/entries/2026-12-26')).toEqual([])
})

test('the last number can not be emptied when another device removed the rest', async () => {
  const day = { measured_on: '2026-12-30', weight_kg: 82.554 }
  const fetch = start('/progress/2026-12-30', { 'GET /progress': [progress(BODY, [{ ...day, neck_cm: 38.1 }]), progress(BODY, [day])] })
  await userEvent.clear(await screen.findByLabelText('Weight (lb)'))
  await press('Save')
  expect((await screen.findByRole('alert')).textContent).toBe('Fill in at least one number.')
  expect(sent(fetch, '/progress/entries/2026-12-30')).toEqual([])
})

test('typing over a kept number no longer says it was kept', async () => {
  start('/progress/add')
  const date = await screen.findByLabelText('Date')
  fireEvent.change(date, { target: { value: '2026-12-01' } })
  await userEvent.type(screen.getByLabelText('Weight (lb)'), '150')
  fireEvent.change(date, { target: { value: '2026-10-15' } })
  expect(screen.getByText(/We kept its weight/)).toBeTruthy()
  await userEvent.type(screen.getByLabelText('Weight (lb)'), '5')
  expect(screen.queryByText(/We kept its/)).toBeNull()
})

test('changing the date never empties or replaces what that day has', async () => {
  const fetch = start('/progress/add', { 'PUT /progress/entries/2026-10-15': [{ status: 200, body: {} }] })
  const date = await screen.findByLabelText('Date')
  fireEvent.change(date, { target: { value: '2026-12-01' } })
  await userEvent.type(screen.getByLabelText('Waist (inches)'), '1')
  await userEvent.clear(screen.getByLabelText('Waist (inches)'))
  await userEvent.type(screen.getByLabelText('Weight (lb)'), '150')
  await userEvent.type(screen.getByLabelText('Neck (inches)'), '15')
  fireEvent.change(date, { target: { value: '2026-10-15' } })
  expect(screen.getByText(/We kept its weight, not what you typed\.$/)).toBeTruthy()
  expect(screen.getByLabelText<HTMLInputElement>('Weight (lb)').value).toBe('190')
  expect(screen.getByLabelText<HTMLInputElement>('Waist (inches)').value).toBe('38')
  await press('Save')
  await screen.findByRole('heading', { name: 'Progress' })
  expect(numbersOf(sent(fetch, '/progress/entries/2026-10-15')[0])).toEqual({ weight_kg: 86.183, waist_cm: 96.52, neck_cm: 38.1 })
})

test('one saved number can be emptied, but not all of them', async () => {
  const fetch = start('/progress/2026-12-30', { 'PUT /progress/entries/2026-12-30': [{ status: 200, body: {} }] })
  await userEvent.clear(await screen.findByLabelText('Body fat (%)'))
  await userEvent.clear(screen.getByLabelText('Weight (lb)'))
  await press('Save')
  expect(screen.getByRole('alert').textContent).toBe('Fill in at least one number.')
  await userEvent.type(screen.getByLabelText('Weight (lb)'), '182')
  await press('Save')
  await screen.findByRole('heading', { name: 'Progress' })
  expect(numbersOf(sent(fetch, '/progress/entries/2026-12-30')[0])).toEqual({ weight_kg: 82.554 })
})

test('a day saved in an earlier time zone can still be changed', async () => {
  const fetch = start('/progress/2026-12-31', {
    'GET /progress': [progress(BODY, [{ measured_on: '2026-12-31', weight_kg: 82.554 }])],
    'PUT /progress/entries/2026-12-31': [{ status: 200, body: {} }],
  })
  await userEvent.type(await screen.findByLabelText('Muscle (%)'), '38')
  await press('Save')
  await screen.findByRole('heading', { name: 'Progress' })
  expect(numbersOf(sent(fetch, '/progress/entries/2026-12-31')[0])).toEqual({ weight_kg: 82.554, muscle_percent: 38 })
})

test('a flat line and a long line both draw', async () => {
  const days = Array.from({ length: 25 }, (_, at) => ({ measured_on: `2026-12-${String(at + 1).padStart(2, '0')}`, muscle_percent: 38 }))
  start('/progress', { 'GET /progress': [progress(BODY, days)] })
  expect(await screen.findByText('No change since Dec 1')).toBeTruthy()
  expect(screen.getByRole('img', { name: 'Muscle: 38% on Dec 1, 38% on Dec 25' }).innerHTML).not.toContain('NaN')
  expect(document.querySelectorAll('.chart circle')).toHaveLength(1)
})

test('a future day is refused', async () => {
  const fetch = start('/progress/add')
  fireEvent.change(await screen.findByLabelText('Date'), { target: { value: '2026-12-31' } })
  await userEvent.type(screen.getByLabelText('Weight (lb)'), '182')
  await press('Save')
  expect(screen.getByRole('alert').textContent).toBe('Please choose today or an earlier day.')
  expect(sent(fetch, '/progress/entries/2026-12-31')).toEqual([])
})

test('the body part lights up, and a click on the body opens its box', async () => {
  start('/progress/add')
  const lit = () => [...document.querySelectorAll('.part.chosen')].map((part) => part.getAttribute('data-part'))
  await userEvent.click(await screen.findByLabelText('Hips (inches)'))
  expect(lit()).toEqual(['hips_cm'])
  await userEvent.click(document.querySelector('[data-part="calf_cm"]')!)
  expect(document.activeElement).toBe(screen.getByLabelText('Calf (inches)'))
  expect(lit()).toEqual(['calf_cm'])
  await userEvent.click(screen.getByLabelText('Muscle (%)'))
  expect(lit()).toEqual([])
})

test('a day is deleted only after asking', async () => {
  const fetch = start('/progress/2026-12-26', { 'DELETE /progress/entries/2026-12-26': [{ status: 404, body: {} }] })
  expect(await screen.findByRole('heading', { name: 'Dec 26' })).toBeTruthy()
  await userEvent.click(await screen.findByRole('button', { name: 'Delete this day' }))
  expect(screen.getByRole('heading', { name: 'Delete Dec 26?' })).toBeTruthy()
  await press('Keep')
  expect(sent(fetch, '/progress/entries/2026-12-26')).toEqual([])
  await press('Delete this day')
  await press('Delete')
  // Already deleted on another device is fine too.
  expect(await screen.findByRole('heading', { name: 'Progress' })).toBeTruthy()
  expect(sent(fetch, '/progress/entries/2026-12-26', 'DELETE')).toHaveLength(1)
})

test('my body switches units without changing a number', async () => {
  const fetch = start('/progress/my-body', { 'PUT /progress/my-body': [{ status: 200, body: {} }] })
  const value = (label: string) => screen.getByLabelText<HTMLInputElement>(label).value
  await screen.findByLabelText('Height (feet)')
  expect([value('Height (feet)'), value('Height (inches)'), value('Target weight (lb)')]).toEqual(['5', '10', '175'])
  await userEvent.click(screen.getByLabelText('Centimeters (cm)'))
  await userEvent.click(screen.getByLabelText('Kilograms (kg)'))
  expect([value('Height (cm)'), value('Target weight (kg)')]).toEqual(['177.8', '79.38'])
  await press('Save')
  await screen.findByRole('heading', { name: 'Progress' })
  expect(bodyOf(sent(fetch, '/progress/my-body')[0])).toEqual({
    preferred_weight_unit: 'kg', length_unit: 'cm', height_cm: 177.8, target_weight_kg: 79.379,
  })
  await fetch.router.navigate('/profile')
  expect((await screen.findByLabelText<HTMLInputElement>('Kilograms (kg)')).checked).toBe(true)
})

test('unreadable inches do not block a height in cm', async () => {
  const fetch = start('/progress/my-body', { 'PUT /progress/my-body': [{ status: 200, body: {} }] })
  await userEvent.type(await screen.findByLabelText('Height (inches)'), 'abc')
  await userEvent.click(screen.getByLabelText('Centimeters (cm)'))
  await userEvent.clear(screen.getByLabelText('Height (cm)'))
  await userEvent.type(screen.getByLabelText('Height (cm)'), '178')
  await press('Save')
  await screen.findByRole('heading', { name: 'Progress' })
  expect(bodyOf(sent(fetch, '/progress/my-body')[0])).toMatchObject({ length_unit: 'cm', height_cm: 178 })
})

test('my body refuses a wrong height and lets me empty both', async () => {
  const fetch = start('/progress/my-body', { 'PUT /progress/my-body': [{ status: 200, body: {} }] })
  const small = await screen.findByLabelText('Height (inches)')
  await userEvent.clear(small)
  await userEvent.type(small, '14')
  await press('Save')
  expect(screen.getByRole('alert').textContent).toBe('Please check your height.')
  await userEvent.clear(small)
  await userEvent.clear(screen.getByLabelText('Height (feet)'))
  await userEvent.clear(screen.getByLabelText('Target weight (lb)'))
  await press('Save')
  await screen.findByRole('heading', { name: 'Progress' })
  expect(bodyOf(sent(fetch, '/progress/my-body')[0])).toMatchObject({ height_cm: null, target_weight_kg: null })
})
