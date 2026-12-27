import { render, screen, waitFor } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { MemoryRouter } from 'react-router'
import { expect, test, vi } from 'vitest'
import { App } from './App'
import { ErrorBoundary } from './components/ErrorBoundary'

type Reply = { status: number; body?: unknown } | 'offline'
const NO: Reply = { status: 401, body: { error: { code: 'unauthorized', request_id: 'r1' } } }
const SESSION: Reply = { status: 200, body: { display_name: 'Jamie', preferred_weight_unit: 'lb', csrf_token: 'session-proof' } }
const PENDING: Reply = { status: 200, body: { csrf_token: 'pending-proof' } }
const OK: Reply = { status: 200, body: {} }

/** Answers each "METHOD /path" from its list, repeating the last answer. */
function open(path: string, replies: Record<string, Reply[]>) {
  const fetch = vi.fn(async (url: string, options: RequestInit) => {
    const list = replies[`${options.method} ${url.replace('/api/v1/auth', '')}`]
    const reply = list && (list.length > 1 ? list.shift() : list[0])
    if (!reply) throw new Error(`Unexpected request: ${options.method} ${url}`)
    if (reply === 'offline') throw new TypeError('offline')
    return new Response(JSON.stringify(reply.body), { status: reply.status })
  })
  vi.stubGlobal('fetch', fetch)
  render(<MemoryRouter initialEntries={[path]}><App /></MemoryRouter>)
  return fetch
}
const sent = (fetch: ReturnType<typeof open>, path: string) =>
  fetch.mock.calls.filter(([url]) => url === `/api/v1/auth${path}`).map(([, options]) => options)

test('a visitor sees Google sign-in', async () => {
  open('/', { 'GET /onboarding': [NO], 'GET /session': [NO] })
  const link = await screen.findByRole('link', { name: 'Continue with Google' })
  expect(link.getAttribute('href')).toBe('/api/v1/auth/google/start')
  expect(screen.queryByRole('alert')).toBeNull()
})

test('a failed Google sign-in says so', async () => {
  open('/auth/error', { 'GET /onboarding': [NO], 'GET /session': [NO] })
  expect((await screen.findByRole('alert')).textContent).toContain('Please try again')
})

test('a new user sets a name and unit once', async () => {
  const fetch = open('/', { 'GET /onboarding': [PENDING, NO], 'GET /session': [NO, SESSION], 'POST /onboarding': [OK] })
  await userEvent.click(await screen.findByRole('button', { name: 'Continue' }))
  expect(screen.getByRole('alert').textContent).toBe('Please enter your name.')
  await userEvent.type(screen.getByLabelText('Your name'), '  Jamie ')
  await userEvent.click(screen.getByLabelText('Kilograms (kg)'))
  await userEvent.click(screen.getByRole('button', { name: 'Continue' }))
  expect(await screen.findByRole('heading', { name: 'Workouts' })).toBeTruthy()
  const post = sent(fetch, '/onboarding').find((o) => o.method === 'POST')!
  expect(JSON.parse(post.body as string)).toEqual({ display_name: 'Jamie', preferred_weight_unit: 'kg' })
  expect(post.headers).toMatchObject({ 'X-CSRF-Token': 'pending-proof' })
})

test('an expired first sign-in goes back to Google', async () => {
  open('/', { 'GET /onboarding': [PENDING], 'GET /session': [NO], 'POST /onboarding': [NO] })
  await userEvent.type(await screen.findByLabelText('Your name'), 'Jamie')
  await userEvent.click(screen.getByRole('button', { name: 'Continue' }))
  expect(await screen.findByRole('link', { name: 'Continue with Google' })).toBeTruthy()
  expect(screen.getByRole('alert')).toBeTruthy()
})

test('the menu opens each screen', async () => {
  open('/', { 'GET /onboarding': [NO], 'GET /session': [SESSION] })
  for (const name of ['Exercises', 'History', 'Workouts']) {
    await userEvent.click(await screen.findByRole('link', { name }))
    expect(screen.getByRole('heading', { name })).toBeTruthy()
  }
})

test('sign out returns to the first screen, and a failure keeps me signed in', async () => {
  const fetch = open('/profile', {
    'GET /onboarding': [NO], 'GET /session': [SESSION],
    'POST /logout': [{ status: 503, body: {} }, OK],
  })
  const button = await screen.findByRole('button', { name: 'Sign out' })
  await userEvent.click(button)
  expect((await screen.findByRole('alert')).textContent).toContain('still signed in')
  await userEvent.click(button)
  expect(await screen.findByRole('link', { name: 'Continue with Google' })).toBeTruthy()
  expect(sent(fetch, '/logout')[0]!.headers).toMatchObject({ 'X-CSRF-Token': 'session-proof' })
})

test('sign out works after signing in again in another tab', async () => {
  const fetch = open('/profile', {
    'GET /onboarding': [NO],
    'GET /session': [SESSION, { status: 200, body: { display_name: 'Jamie', preferred_weight_unit: 'lb', csrf_token: 'newer-proof' } }],
    'POST /logout': [{ status: 403, body: {} }, OK],
  })
  await userEvent.click(await screen.findByRole('button', { name: 'Sign out' }))
  await waitFor(() => expect(sent(fetch, '/session')).toHaveLength(2))
  await userEvent.click(await screen.findByRole('button', { name: 'Sign out' }))
  expect(await screen.findByRole('link', { name: 'Continue with Google' })).toBeTruthy()
  expect(sent(fetch, '/logout')[1]!.headers).toMatchObject({ 'X-CSRF-Token': 'newer-proof' })
})

test.each<[string, Reply, string]>([
  ['no connection', 'offline', "Can't connect"],
  ['an API problem', { status: 503, body: {} }, 'Something went wrong'],
])(
  '%s offers a retry, not a sign-in',
  async (_, problem, title) => {
    open('/', { 'GET /onboarding': [NO], 'GET /session': [problem, SESSION] })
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
