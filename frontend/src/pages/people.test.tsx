import { screen, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { expect, test } from 'vitest'
import { NO, open, SIGNED_IN, type Reply } from '../test/open'

const OWNER: Record<string, Reply[]> = {
  'GET /auth/onboarding': [NO],
  'GET /auth/session': [{ status: 200, body: { display_name: 'Jamie', preferred_weight_unit: 'lb', csrf_token: 'session-proof', is_owner: true } }],
}
const PEOPLE: Reply = { status: 200, body: { items: [
  { display_name: 'maya', email: 'maya@example.com', joined_at: '2026-12-30T12:00:00Z', last_sign_in_at: '2026-12-31T12:00:00Z', is_you: false },
  { display_name: 'Leo', email: null, joined_at: '2026-12-29T12:00:00Z', last_sign_in_at: '2026-12-29T12:00:00Z', is_you: false },
  { display_name: 'Jamie', email: 'jamie@example.com', joined_at: '2026-12-28T12:00:00Z', last_sign_in_at: '2027-01-02T12:00:00Z', is_you: true },
] } }

const names = () => within(screen.getByRole('list')).getAllByRole('listitem').map((row) => row.querySelector('strong')!.textContent)

test('the owner opens the list from the profile, which shows the total', async () => {
  open('/profile', { ...OWNER, 'GET /people': [PEOPLE] })
  await userEvent.click(await screen.findByRole('link', { name: 'People 3 registered' }))
  expect(await screen.findByText('3 registered')).toBeTruthy()
  expect(screen.getByText('maya@example.com')).toBeTruthy()
  expect(screen.getByText('Email shows after the next sign-in')).toBeTruthy()
  expect(screen.getByText('Joined Dec 28, 2026 · Last sign-in Jan 2, 2027')).toBeTruthy()
  expect(names()).toEqual(['maya', 'Leo', 'Jamie (you)'])
})

test('the list sorts by each choice, both ways', async () => {
  open('/people', { ...OWNER, 'GET /people': [PEOPLE] })
  const sort = await screen.findByRole('combobox', { name: 'Sort by' })
  await userEvent.click(screen.getByRole('button', { name: 'Newest first' }))
  expect(names()).toEqual(['Jamie (you)', 'Leo', 'maya'])

  await userEvent.selectOptions(sort, 'Last sign-in')
  expect(names()).toEqual(['Jamie (you)', 'maya', 'Leo'])
  await userEvent.click(screen.getByRole('button', { name: 'Newest first' }))
  expect(names()).toEqual(['Leo', 'maya', 'Jamie (you)'])

  await userEvent.selectOptions(sort, 'Name')
  expect(names()).toEqual(['Jamie (you)', 'Leo', 'maya'])
  await userEvent.click(screen.getByRole('button', { name: 'A to Z' }))
  expect(names()).toEqual(['maya', 'Leo', 'Jamie (you)'])
})

test('nobody else sees the button or the page', async () => {
  const fetch = open('/profile', SIGNED_IN)
  await screen.findByRole('heading', { name: 'Profile' })
  expect(screen.queryByRole('link', { name: /People/ })).toBeNull()
  await fetch.router.navigate('/people')
  expect(await screen.findByRole('heading', { name: 'Workouts' })).toBeTruthy()
  expect(fetch.mock.calls.some(([url]) => url === '/api/v1/people')).toBe(false)
})
