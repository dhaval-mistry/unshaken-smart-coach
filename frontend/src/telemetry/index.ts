/**
 * Sends safe traces and logs to our own Alloy. Alloy counts requests and errors
 * from the traces, so the app does not send metrics itself.
 *
 * Never add names, emails, workout values, error messages or full addresses here.
 * Telemetry must never break the app, so every entry point catches its own errors.
 */
import { ROOT_CONTEXT, SeverityNumber, SpanStatusCode, trace, type Context, type Span, type Tracer } from '@opentelemetry/api'
import { OTLPLogExporter } from '@opentelemetry/exporter-logs-otlp-http'
import { OTLPTraceExporter } from '@opentelemetry/exporter-trace-otlp-http'
import { resourceFromAttributes } from '@opentelemetry/resources'
import { BatchLogRecordProcessor, LoggerProvider, type LogRecordProcessor } from '@opentelemetry/sdk-logs'
import { BatchSpanProcessor, TracerProvider, type SpanProcessor } from '@opentelemetry/sdk-trace'

let tracer: Tracer | undefined
let logger: ReturnType<LoggerProvider['getLogger']> | undefined

type Attributes = Record<string, string | number>
const LEVELS = {
  info: { severityNumber: SeverityNumber.INFO, severityText: 'INFO' },
  error: { severityNumber: SeverityNumber.ERROR, severityText: 'ERROR' },
}

export function startTelemetry(processors?: { spans: SpanProcessor; logs: LogRecordProcessor }) {
  safely(() => {
    const { spans, logs } = processors ?? {
      spans: new BatchSpanProcessor({ exporter: new OTLPTraceExporter({ url: '/telemetry/v1/traces' }) }),
      logs: new BatchLogRecordProcessor({ exporter: new OTLPLogExporter({ url: '/telemetry/v1/logs' }) }),
    }
    const resource = resourceFromAttributes({ 'service.name': 'unshaken-app' })
    tracer = new TracerProvider({ resource, spanProcessors: [spans] }).getTracer('unshaken.app')
    logger = new LoggerProvider({ resource, processors: [logs] }).getLogger('unshaken.app')
    log('info', 'app.started')
  })
}

/** Follows one API call. Send `headers` with it so the API joins the same trace. */
export function startRequest(method: string, path: string) {
  let span: Span | undefined
  const headers: Record<string, string> = {}
  const route = safePath(path)
  safely(() => {
    span = tracer?.startSpan(`${method} ${route}`, {
      root: true,
      attributes: { 'http.request.method': method, 'http.route': route, 'app.screen': safePath(location.pathname) },
    })
    if (!span) return
    const { traceId, spanId } = span.spanContext()
    headers.traceparent = `00-${traceId}-${spanId}-01`
  })

  /** `status` is 0 when no answer came back. */
  function end(status: number, requestId?: string) {
    safely(() => {
      if (!span) return
      span.setAttribute('http.response.status_code', status)
      if (requestId) span.setAttribute('request.id', requestId)
      if (status === 0 || status >= 500) span.setStatus({ code: SpanStatusCode.ERROR })
      // 401 only means "not signed in", which every new visitor gets.
      // 404 here only means "no workout in progress".
      const normal = status === 401 || (status === 404 && route === '/workout-sessions/active')
      if (status === 0 || (status >= 400 && !normal)) {
        log('error', 'app.request.failed', {
          'http.request.method': method,
          'http.route': route,
          'http.response.status_code': status,
          ...(requestId && { 'request.id': requestId }),
        }, trace.setSpan(ROOT_CONTEXT, span))
      }
      span.end()
    })
  }
  return { headers, end }
}

/** Records what kind of error it was and where in our code, never its message. */
export function recordError(error: unknown) {
  safely(() => {
    const name = error instanceof Error && /^\w{1,40}$/.test(error.name) ? error.name : 'Unknown'
    const place = error instanceof Error ? /\/assets\/([\w.-]+\.js:\d+:\d+)/.exec(error.stack ?? '')?.[1] : undefined
    log('error', 'app.error', { 'error.type': name, ...(place && { 'code.location': place }) })
  })
}

/** Catches what no screen handled. */
export function watchForErrors() {
  addEventListener('error', (event) => recordError(event.error))
  addEventListener('unhandledrejection', (event) => recordError(event.reason))
}

function log(level: keyof typeof LEVELS, body: string, attributes: Attributes = {}, context: Context = ROOT_CONTEXT) {
  logger?.emit({
    ...LEVELS[level],
    body,
    context,
    attributes: { 'app.screen': safePath(location.pathname), ...attributes },
  })
}

/** Drops query text and hides IDs, so an address never carries private data. */
export function safePath(path: string) {
  const clean = path.split(/[?#]/)[0]!.replace(/[0-9a-f]{8}(-[0-9a-f]{4}){3}-[0-9a-f]{12}/gi, '{id}')
  return /^(\/([a-z-]+|\{id\}))*\/?$/.test(clean) ? clean || '/' : 'other'
}

function safely(work: () => void) {
  try {
    work()
  } catch {
    // Losing one record is better than breaking a workout.
  }
}
