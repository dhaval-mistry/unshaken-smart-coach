import { render } from '@testing-library/react'
import { createMemoryRouter, RouterProvider } from 'react-router'
import { vi } from 'vitest'
import { App } from '../App'

export type Reply = { status: number; body?: unknown } | 'offline'
export const NO: Reply = { status: 401, body: { error: { code: 'unauthorized', request_id: 'r1' } } }
export const SESSION: Reply = { status: 200, body: { display_name: 'Jamie', preferred_weight_unit: 'lb', csrf_token: 'session-proof', is_owner: false } }
export const SIGNED_IN: Record<string, Reply[]> = { 'GET /auth/onboarding': [NO], 'GET /auth/session': [SESSION] }

export const NO_WORKOUT: Reply = { status: 404, body: { error: { code: 'not_found', request_id: 'r2' } } }

const ALWAYS: Record<string, Reply[]> = {
  'GET /workout-sessions/active': [NO_WORKOUT],
  'GET /progress': [{ status: 200, body: { my_body: { preferred_weight_unit: 'lb', length_unit: 'in', height_cm: null, target_weight_kg: null }, entries: [] } }],
  'GET /workout-history?limit=50': [{ status: 200, body: { items: [], next_cursor: null } }],
  'GET /workout-templates/next': [{ status: 200, body: { template: null, last_done_at: null } }],
  'GET /workout-templates?limit=100': [{ status: 200, body: { items: [], next_cursor: null } }],
}

/** Opens the app. Answers each "METHOD /path" from its list, repeating the last answer. */
export function open(path: string, given: Record<string, Reply[]>) {
  const replies = { ...ALWAYS, ...given }
  const fetch = vi.fn(async (url: string, options: RequestInit) => {
    const list = replies[`${options.method} ${url.replace('/api/v1', '')}`]
    const reply = list && (list.length > 1 ? list.shift() : list[0])
    if (!reply) throw new Error(`Unexpected request: ${options.method} ${url}`)
    if (reply === 'offline') throw new TypeError('offline')
    return new Response(reply.status === 204 ? null : JSON.stringify(reply.body), { status: reply.status })
  })
  vi.stubGlobal('fetch', fetch)
  const router = createMemoryRouter([{ path: '*', element: <App /> }], { initialEntries: [path] })
  render(<RouterProvider router={router} />)
  return Object.assign(fetch, { router })
}

export const sent = (fetch: ReturnType<typeof open>, path: string, method?: string) =>
  fetch.mock.calls.filter(([url, options]) => url === `/api/v1${path}` && (!method || options.method === method)).map(([, options]) => options)
