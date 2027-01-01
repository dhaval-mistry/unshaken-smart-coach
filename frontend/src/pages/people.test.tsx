import { screen, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { expect, test } from 'vitest'
import { NO, open, sent, SIGNED_IN, type Reply } from '../test/open'

const OWNER: Record<string, Reply[]> = {
  'GET /auth/onboarding': [NO],
  'GET /auth/session': [{ status: 200, body: { display_name: 'Jamie', preferred_weight_unit: 'lb', csrf_token: 'session-proof', is_owner: true } }],
}
const PEOPLE: Reply = { status: 200, body: { items: [
  { id: 'p1', deletion_requested_at: '2026-12-31T13:00:00.123456Z', display_name: 'maya', email: 'maya@example.com', joined_at: '2026-12-30T12:00:00Z', last_sign_in_at: '2026-12-31T12:00:00Z', is_you: false },
  { id: 'p2', deletion_requested_at: null, display_name: 'Leo', email: null, joined_at: '2026-12-29T12:00:00Z', last_sign_in_at: '2026-12-29T12:00:00Z', is_you: false },
  { id: 'p3', deletion_requested_at: null, display_name: 'Jamie', email: 'jamie@example.com', joined_at: '2026-12-28T12:00:00Z', last_sign_in_at: '2027-01-02T12:00:00Z', is_you: true },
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

test('I search by name or email, see who asked, and sorting still works', async () => {
  open('/people', { ...OWNER, 'GET /people': [PEOPLE] })
  const search = await screen.findByRole('searchbox', { name: 'Search name or email' })
  await userEvent.type(search, 'EXAMPLE.com')
  expect(names()).toEqual(['maya', 'Jamie (you)'])
  await userEvent.click(screen.getByRole('button', { name: 'Newest first' }))
  expect(names()).toEqual(['Jamie (you)', 'maya'])
  await userEvent.clear(search)
  await userEvent.type(search, 'leo')
  expect(names()).toEqual(['Leo'])
  await userEvent.type(search, 'x')
  expect(screen.getByText('Nobody found.')).toBeTruthy()

  await userEvent.clear(search)
  await userEvent.click(screen.getByRole('button', { name: 'Asked to delete: 1' }))
  expect(names()).toEqual(['maya'])
  expect(screen.getByText('Asked to delete Dec 31, 2026')).toBeTruthy()

  // Back from a person shows the same list.
  await userEvent.click(screen.getByRole('link', { name: /maya/ }))
  expect(await screen.findByRole('heading', { name: 'maya' })).toBeTruthy()
  await userEvent.click(screen.getByRole('link', { name: 'People' }))
  expect(names()).toEqual(['maya'])
  expect(screen.getByRole('button', { name: 'Oldest first' })).toBeTruthy()
})

test('I delete a person, after a question that shows who it is', async () => {
  const left: Reply = { status: 200, body: { items: (PEOPLE as { body: { items: unknown[] } }).body.items.slice(1) } }
  const fetch = open('/people/p1', {
    ...OWNER, 'GET /people': [PEOPLE, left], 'POST /people/p1/delete': [{ status: 503, body: {} }, { status: 204 }],
  })
  await userEvent.click(await screen.findByRole('button', { name: 'Delete forever' }))
  await userEvent.click(screen.getByRole('button', { name: 'Cancel' }))
  expect(sent(fetch, '/people/p1/delete')).toHaveLength(0)

  await userEvent.click(screen.getByRole('button', { name: 'Delete forever' }))
  const box = within(screen.getByRole('dialog', { name: 'Delete maya forever?' }))
  expect(box.getByText(/^maya@example.com/).textContent).not.toContain('did not ask')
  await userEvent.click(box.getByRole('button', { name: 'Delete forever' }))
  expect((await box.findByRole('alert')).textContent).toContain('Please try again')
  await userEvent.click(box.getByRole('button', { name: 'Delete forever' }))
  expect(await screen.findByText('maya was deleted.')).toBeTruthy()
  expect(await screen.findByText('2 registered')).toBeTruthy()
  expect(names()).toEqual(['Leo', 'Jamie (you)'])
  // The exact date goes back, so the server can compare it.
  expect(JSON.parse(sent(fetch, '/people/p1/delete')[1]!.body as string)).toEqual({ deletion_requested_at: '2026-12-31T13:00:00.123456Z' })
})

test('someone who came back meanwhile is not deleted', async () => {
  const items = (PEOPLE as { body: { items: { id: string }[] } }).body.items
  const back: Reply = { status: 200, body: { items: items.map((one) => ({ ...one, deletion_requested_at: null })) } }
  open('/people/p1', { ...OWNER, 'GET /people': [PEOPLE, back], 'POST /people/p1/delete': [{ status: 409, body: {} }] })
  await userEvent.click(await screen.findByRole('button', { name: 'Delete forever' }))
  await userEvent.click(within(screen.getByRole('dialog')).getByRole('button', { name: 'Delete forever' }))
  expect((await screen.findByRole('alert')).textContent).toContain('nothing was deleted')
  await userEvent.click(await screen.findByRole('button', { name: 'Delete forever' }))
  expect(within(screen.getByRole('dialog')).getByText(/did not ask for this/)).toBeTruthy()
})

test("I can't delete myself", async () => {
  open('/people/p3', { ...OWNER, 'GET /people': [PEOPLE] })
  expect(await screen.findByRole('heading', { name: 'Jamie (you)' })).toBeTruthy()
  expect(screen.queryByRole('button', { name: 'Delete forever' })).toBeNull()
})
