import { InMemoryLogRecordExporter, SimpleLogRecordProcessor } from '@opentelemetry/sdk-logs'
import { InMemorySpanExporter, SimpleSpanProcessor } from '@opentelemetry/sdk-trace'
import { beforeEach, expect, test, vi } from 'vitest'
import { api } from './api/client'
import { recordError, safePath, startAppTelemetry, startRequest } from './telemetry'

const spans = new InMemorySpanExporter()
const logs = new InMemoryLogRecordExporter()
const ID = '0f8fad5b-d9cb-469f-a165-70867728950e'

const reply = (status: number, body: unknown = {}) =>
  vi.stubGlobal('fetch', vi.fn(async () => new Response(JSON.stringify(body), { status, headers: { 'X-Request-ID': ID } })))
const written = () => logs.getFinishedLogRecords().map(({ body, attributes }) => ({ body, ...attributes }))

test('telemetry is optional: calls work before it starts', () => {
  const request = startRequest('GET', '/auth/session')
  expect(request.headers).toEqual({})
  request.end(200)
  recordError(new Error('x'))
})

beforeEach(({ task }) => {
  if (task.name.startsWith('telemetry is optional')) return
  startAppTelemetry({ spans: new SimpleSpanProcessor({ exporter: spans }), logs: new SimpleLogRecordProcessor({ exporter: logs }) })
  spans.reset()
  logs.reset()
})

test('an API call carries its trace to the API', async () => {
  reply(200)
  await api(`/workout-sessions/${ID}/finish`, { method: 'POST', body: { note: 'private' } })
  const [span] = spans.getFinishedSpans()
  const { traceId, spanId } = span!.spanContext()
  const sent = vi.mocked(fetch).mock.calls[0]![1]!.headers
  expect(sent).toMatchObject({ traceparent: `00-${traceId}-${spanId}-01` })
  expect(span!.name).toBe('POST /workout-sessions/{id}/finish')
  expect(span!.attributes).toEqual({
    'http.request.method': 'POST', 'http.route': '/workout-sessions/{id}/finish',
    'http.response.status_code': 200, 'app.screen': '/', 'request.id': ID,
  })
  expect(written()).toEqual([])
})

test('a failed call is logged inside its trace, without the private parts', async () => {
  reply(503, { error: { code: 'database_unavailable', message: 'private', request_id: ID } })
  await expect(api('/exercises?q=private')).rejects.toMatchObject({ status: 503 })
  const [record] = logs.getFinishedLogRecords()
  expect(record!.spanContext?.traceId).toBe(spans.getFinishedSpans()[0]!.spanContext().traceId)
  expect(written()).toEqual([{
    body: 'app.request.failed', 'app.screen': '/', 'http.request.method': 'GET', 'http.route': '/exercises',
    'http.response.status_code': 503, 'request.id': ID,
  }])
})

test('no connection counts as a failure, but being signed out does not', async () => {
  vi.stubGlobal('fetch', vi.fn(async () => { throw new TypeError('offline') }))
  await expect(api('/auth/session')).rejects.toMatchObject({ status: 0 })
  expect(written()).toHaveLength(1)
  reply(401)
  await expect(api('/auth/session')).rejects.toMatchObject({ status: 401 })
  expect(written()).toHaveLength(1)
  expect(spans.getFinishedSpans()).toHaveLength(2)
})

test('an app error keeps its type and place, not its message', () => {
  const error = new RangeError('Jamie lifted 200')
  error.stack = 'RangeError: Jamie lifted 200\n at x (https://localhost:8443/assets/index-Ab_1.js:3:41)'
  recordError(error)
  recordError('Jamie')
  expect(written()).toEqual([
    { body: 'app.error', 'app.screen': '/', 'error.type': 'RangeError', 'code.location': 'index-Ab_1.js:3:41' },
    { body: 'app.error', 'app.screen': '/', 'error.type': 'Unknown' },
  ])
})

test.each([
  ['/', '/'], ['/exercises?q=bench', '/exercises'], [`/history/${ID.toUpperCase()}`, '/history/{id}'],
  ['/progress/entries/2026-12-30', '/progress/entries/{id}'], ['/history/Jamie Smith', 'other'], ['/x/123', 'other'],
])('%s is recorded as %s', (path, safe) => expect(safePath(path)).toBe(safe))

test('having no workout in progress is not an error', async () => {
  reply(404)
  await expect(api('/workout-sessions/active')).rejects.toMatchObject({ status: 404 })
  expect(written()).toEqual([])
  await expect(api('/workout-templates/x')).rejects.toMatchObject({ status: 404 })
  expect(written()).toHaveLength(1)
})
