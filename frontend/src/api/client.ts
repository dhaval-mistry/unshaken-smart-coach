/** The one place that talks to our API. */
import { startRequest } from '../telemetry'

export class ApiError extends Error {
  /** `status` is 0 when the API could not be reached. */
  constructor(readonly status: number, readonly code: string, readonly requestId?: string) {
    super(code)
  }
}

export type Options = {
  method?: 'GET' | 'POST' | 'PUT' | 'PATCH' | 'DELETE'
  body?: unknown
  csrfToken?: string
}

export async function api<T>(path: string, { method = 'GET', body, csrfToken }: Options = {}): Promise<T> {
  const request = startRequest(method, path)
  const headers = { ...request.headers }
  if (csrfToken) headers['X-CSRF-Token'] = csrfToken
  if (body !== undefined) headers['Content-Type'] = 'application/json'

  let response: Response
  try {
    response = await fetch(`/api/v1${path}`, {
      method,
      headers,
      cache: 'no-store',
      // A request that hangs must not hold up the next one.
      signal: AbortSignal.timeout(20_000),
      body: body === undefined ? undefined : JSON.stringify(body),
    })
  } catch {
    request.end(0)
    throw new ApiError(0, 'unreachable')
  }
  request.end(response.status, response.headers.get('X-Request-ID') ?? undefined)
  if (!response.ok) {
    const problem = await response.json().catch(() => null)
    throw new ApiError(response.status, problem?.error?.code ?? 'unknown', problem?.error?.request_id)
  }
  if (response.status === 204) return undefined as T
  return response.json().catch(() => {
    throw new ApiError(response.status, 'unreadable')
  })
}
