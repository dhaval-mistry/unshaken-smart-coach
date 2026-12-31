/**
 * Safe traces and logs for any web app. Call `startTelemetry` once with your own names.
 * Alloy counts requests and errors from the traces, so the browser sends no metrics itself.
 *
 * Never add names, emails, private values, error messages or full addresses here.
 * Telemetry must never break the app, so every entry point catches its own errors.
 */
import { ROOT_CONTEXT, SeverityNumber, SpanStatusCode, trace, type Context, type Span, type Tracer } from '@opentelemetry/api'
import { OTLPLogExporter } from '@opentelemetry/exporter-logs-otlp-http'
import { OTLPTraceExporter } from '@opentelemetry/exporter-trace-otlp-http'
import { resourceFromAttributes } from '@opentelemetry/resources'
import { BatchLogRecordProcessor, LoggerProvider, type LogRecordProcessor } from '@opentelemetry/sdk-logs'
import { BatchSpanProcessor, TracerProvider, type SpanProcessor } from '@opentelemetry/sdk-trace'

export type Settings = {
  /** The name shown in Grafana, for example "shop-app". */
  service: string
  /** The name of the code that sends, for example "shop.app". */
  scope: string
  /** Where to send, on the app's own address. Default "/telemetry". */
  url?: string
  /** Answers of 400 and above that are normal and must not be logged as failures. */
  isNormal?: (route: string, status: number) => boolean
  /** Used by tests in place of the network. */
  processors?: { spans: SpanProcessor; logs: LogRecordProcessor }
}

let isNormal: Settings['isNormal']
let tracer: Tracer | undefined
let logger: ReturnType<LoggerProvider['getLogger']> | undefined

type Attributes = Record<string, string | number>
const LEVELS = {
  info: { severityNumber: SeverityNumber.INFO, severityText: 'INFO' },
  error: { severityNumber: SeverityNumber.ERROR, severityText: 'ERROR' },
}

export function startTelemetry({ service, scope, url = '/telemetry', processors, ...rest }: Settings) {
  safely(() => {
    isNormal = rest.isNormal
    const { spans, logs } = processors ?? {
      spans: new BatchSpanProcessor({ exporter: new OTLPTraceExporter({ url: `${url}/v1/traces` }) }),
      logs: new BatchLogRecordProcessor({ exporter: new OTLPLogExporter({ url: `${url}/v1/logs` }) }),
    }
    const resource = resourceFromAttributes({ 'service.name': service })
    tracer = new TracerProvider({ resource, spanProcessors: [spans] }).getTracer(scope)
    logger = new LoggerProvider({ resource, processors: [logs] }).getLogger(scope)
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
      if (status === 0 || (status >= 400 && !isNormal?.(route, status))) {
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

/** Drops query text and hides IDs and dates, so an address never carries private data. */
export function safePath(path: string) {
  const clean = path.split(/[?#]/)[0]!.replace(/[0-9a-f]{8}(-[0-9a-f]{4}){3}-[0-9a-f]{12}|\b\d{4}-\d{2}-\d{2}\b/gi, '{id}')
  return /^(\/([a-z-]+|\{id\}))*\/?$/.test(clean) ? clean || '/' : 'other'
}

function safely(work: () => void) {
  try {
    work()
  } catch {
    // Losing one record is better than breaking the app.
  }
}
