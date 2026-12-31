import { render, screen, waitFor, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { expect, test, vi } from 'vitest'
import { ErrorBoundary } from './components/ErrorBoundary'
import { NO, open, sent, SESSION, type Reply } from './test/open'

const PENDING: Reply = { status: 200, body: { csrf_token: 'pending-proof' } }
const OK: Reply = { status: 200, body: {} }

test('a visitor sees Google sign-in', async () => {
  open('/', { 'GET /auth/onboarding': [NO], 'GET /auth/session': [NO] })
  const link = await screen.findByRole('link', { name: 'Continue with Google' })
  expect(link.getAttribute('href')).toBe('/api/v1/auth/google/start')
  expect(screen.queryByRole('alert')).toBeNull()
})

test('anyone can read the privacy page, even when the server is down', async () => {
  const fetch = open('/privacy', { 'GET /auth/onboarding': [NO], 'GET /auth/session': [NO] })
  expect(screen.getByRole('heading', { name: 'Privacy' })).toBeTruthy()
  expect(fetch).not.toHaveBeenCalled()
  await userEvent.click(screen.getByRole('link', { name: 'Back' }))
  await userEvent.click(await screen.findByRole('link', { name: 'Privacy' }))
  expect(screen.getByRole('heading', { name: 'Privacy' })).toBeTruthy()
})

test('a failed Google sign-in says so', async () => {
  open('/auth/error', { 'GET /auth/onboarding': [NO], 'GET /auth/session': [NO] })
  expect((await screen.findByRole('alert')).textContent).toContain('Please try again')
})

test('someone not on the list is told how to join', async () => {
  open('/auth/not-invited', { 'GET /auth/onboarding': [NO], 'GET /auth/session': [NO] })
  expect((await screen.findByRole('alert')).textContent).toContain("isn't invited yet")
})

test('a new user sets a name and unit once', async () => {
  const fetch = open('/', { 'GET /auth/onboarding': [PENDING, NO], 'GET /auth/session': [NO, SESSION], 'POST /auth/onboarding': [OK] })
  await userEvent.click(await screen.findByRole('button', { name: 'Continue' }))
  expect(screen.getByRole('alert').textContent).toBe('Please enter your name.')
  await userEvent.type(screen.getByLabelText('Your name'), '  Jamie ')
  await userEvent.click(screen.getByLabelText('Kilograms (kg)'))
  await userEvent.click(screen.getByRole('button', { name: 'Continue' }))
  expect(await screen.findByRole('heading', { name: 'Workouts' })).toBeTruthy()
  const post = sent(fetch, '/auth/onboarding').find((o) => o.method === 'POST')!
  expect(JSON.parse(post.body as string)).toEqual({ display_name: 'Jamie', preferred_weight_unit: 'kg' })
  expect(post.headers).toMatchObject({ 'X-CSRF-Token': 'pending-proof' })
})

test('an expired first sign-in goes back to Google', async () => {
  open('/', { 'GET /auth/onboarding': [PENDING], 'GET /auth/session': [NO], 'POST /auth/onboarding': [NO] })
  await userEvent.type(await screen.findByLabelText('Your name'), 'Jamie')
  await userEvent.click(screen.getByRole('button', { name: 'Continue' }))
  expect(await screen.findByRole('link', { name: 'Continue with Google' })).toBeTruthy()
  expect(screen.getByRole('alert')).toBeTruthy()
})

test('the menu opens each screen', async () => {
  open('/', { 'GET /auth/onboarding': [NO], 'GET /auth/session': [SESSION] })
  for (const name of ['Exercises', 'Progress', 'History', 'Workouts']) {
    await userEvent.click(await screen.findByRole('link', { name }))
    expect(screen.getByRole('heading', { name })).toBeTruthy()
  }
})

test('I can change my name and unit', async () => {
  const fetch = open('/profile', {
    'GET /auth/onboarding': [NO], 'GET /auth/session': [SESSION],
    'PATCH /profile': ['offline', { status: 200, body: { display_name: 'Sam', preferred_weight_unit: 'kg' } }],
  })
  const name = await screen.findByLabelText('Your name')
  await userEvent.clear(name)
  await userEvent.click(screen.getByRole('button', { name: 'Save' }))
  expect(screen.getByRole('alert').textContent).toBe('Please enter your name.')
  await userEvent.type(name, ' Sam ')
  await userEvent.click(screen.getByLabelText('Kilograms (kg)'))
  await userEvent.click(screen.getByRole('button', { name: 'Save' }))
  expect((await screen.findByRole('alert')).textContent).toContain("Can't connect")
  await userEvent.click(screen.getByRole('button', { name: 'Save' }))
  expect((await screen.findByRole('status')).textContent).toBe('Saved.')
  expect(screen.getByRole('link', { name: 'Your profile' }).textContent).toBe('S')
  const patch = sent(fetch, '/profile', 'PATCH')[1]!
  expect(JSON.parse(patch.body as string)).toEqual({ display_name: 'Sam', preferred_weight_unit: 'kg' })
  expect(patch.headers).toMatchObject({ 'X-CSRF-Token': 'session-proof' })
})

test('sign out returns to the first screen, and a failure keeps me signed in', async () => {
  const fetch = open('/profile', {
    'GET /auth/onboarding': [NO], 'GET /auth/session': [SESSION],
    'POST /auth/logout': [{ status: 503, body: {} }, OK],
  })
  const button = await screen.findByRole('button', { name: 'Sign out' })
  await userEvent.click(button)
  expect((await screen.findByRole('alert')).textContent).toContain('still signed in')
  await userEvent.click(button)
  expect(await screen.findByRole('link', { name: 'Continue with Google' })).toBeTruthy()
  expect(sent(fetch, '/auth/logout')[0]!.headers).toMatchObject({ 'X-CSRF-Token': 'session-proof' })
})

test('sign out works after signing in again in another tab', async () => {
  const fetch = open('/profile', {
    'GET /auth/onboarding': [NO],
    'GET /auth/session': [SESSION, { status: 200, body: { display_name: 'Jamie', preferred_weight_unit: 'lb', csrf_token: 'newer-proof' } }],
    'POST /auth/logout': [{ status: 403, body: {} }, OK],
  })
  await userEvent.click(await screen.findByRole('button', { name: 'Sign out' }))
  await waitFor(() => expect(sent(fetch, '/auth/session')).toHaveLength(2))
  await userEvent.click(await screen.findByRole('button', { name: 'Sign out' }))
  expect(await screen.findByRole('link', { name: 'Continue with Google' })).toBeTruthy()
  expect(sent(fetch, '/auth/logout')[1]!.headers).toMatchObject({ 'X-CSRF-Token': 'newer-proof' })
})

test('I can ask to delete my account, after a question', async () => {
  const fetch = open('/profile', {
    'GET /auth/onboarding': [NO], 'GET /auth/session': [SESSION],
    'POST /profile/delete-request': [{ status: 503, body: {} }, { status: 204 }],
  })
  await userEvent.click(await screen.findByRole('button', { name: 'Delete my account' }))
  await userEvent.click(screen.getByRole('button', { name: 'Keep my account' }))
  expect(screen.queryByRole('dialog')).toBeNull()
  expect(sent(fetch, '/profile/delete-request')).toHaveLength(0)

  await userEvent.click(screen.getByRole('button', { name: 'Delete my account' }))
  const yes = within(screen.getByRole('dialog')).getByRole('button', { name: 'Delete my account' })
  await userEvent.click(yes)
  expect((await screen.findByRole('alert')).textContent).toContain('Please try again')
  await userEvent.click(yes)
  expect((await screen.findByRole('status')).textContent).toContain('was sent')
  expect(screen.getByRole('link', { name: 'Continue with Google' })).toBeTruthy()
  expect(sent(fetch, '/profile/delete-request')[1]!.headers).toMatchObject({ 'X-CSRF-Token': 'session-proof' })
})

test.each<[string, number, string]>([
  ['another account signed in from another tab: nothing is deleted', 403, 'nothing was deleted'],
  ['the sign-in ended: the app does not say it worked', 401, "can't tell if your delete request was sent"],
])('asking to delete when %s', async (_, status, message) => {
  const fetch = open('/profile', {
    'GET /auth/onboarding': [NO], 'GET /auth/session': [SESSION],
    'POST /profile/delete-request': [{ status, body: {} }],
  })
  await userEvent.click(await screen.findByRole('button', { name: 'Delete my account' }))
  await userEvent.click(within(screen.getByRole('dialog')).getByRole('button', { name: 'Delete my account' }))
  expect((await screen.findByRole('alert')).textContent).toContain(message)
  expect(sent(fetch, '/profile/delete-request')).toHaveLength(1)
})

test('the owner has no delete button', async () => {
  open('/profile', {
    'GET /auth/onboarding': [NO], 'GET /people': [{ status: 200, body: { items: [] } }],
    'GET /auth/session': [{ status: 200, body: { display_name: 'Jamie', preferred_weight_unit: 'lb', csrf_token: 'session-proof', is_owner: true } }],
  })
  expect(await screen.findByRole('button', { name: 'Sign out' })).toBeTruthy()
  expect(screen.queryByRole('button', { name: 'Delete my account' })).toBeNull()
})

test('someone who comes back is told their request was cancelled', async () => {
  const fetch = open('/auth/welcome-back', { 'GET /auth/onboarding': [NO], 'GET /auth/session': [SESSION] })
  expect((await screen.findByText(/^Welcome back, Jamie/)).textContent).toContain('delete request was cancelled')
  expect(fetch.router.state.location.pathname).toBe('/')
})

test.each<[string, Reply, string]>([
  ['no connection', 'offline', "Can't connect"],
  ['an API problem', { status: 503, body: {} }, 'Something went wrong'],
])(
  '%s offers a retry, not a sign-in',
  async (_, problem, title) => {
    open('/', { 'GET /auth/onboarding': [NO], 'GET /auth/session': [problem, SESSION] })
    expect(await screen.findByRole('heading', { name: title })).toBeTruthy()
    await userEvent.click(screen.getByRole('button', { name: 'Try again' }))
    expect(await screen.findByRole('heading', { name: 'Workouts' })).toBeTruthy()
  },
)

test('a broken screen shows a message, not a blank page', () => {
  vi.spyOn(console, 'error').mockImplementation(() => {})
  const Broken = () => { throw new Error('broken') }
  render(<ErrorBoundary><Broken /></ErrorBoundary>)
  expect(screen.getByRole('heading', { name: 'Something went wrong' })).toBeTruthy()
})
